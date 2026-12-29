"""A store of strategies: the firm's list, and the behaviour every store shares.

A `Store` holds the strategies a firm keeps, by name, with the builders of any prepared data they
read. Its methods find a strategy by name (refusing an unknown name with the names it holds), give
its weights at the last bar, walk it forward over a returns table, and summarise the result. A
firm's command line and its served tools call the same methods, so a rule's numbers and warnings
come from one place. Results are research: the weights a rule gives today, and how it would have
done. They are not orders, and nothing here reads positions or sends anything.

Missing returns are passed as NaN, never as zero: a gap in a returns table is unknown, not a flat
bar. Every result's warnings say how many values were missing and which assets they are in.

Builders (`Store`'s ``builders``) take the price panel, or, when their one parameter is annotated
`BuilderInput`, a `BuilderInput` with the prices, the dates, the assets, and the store's named
``series`` (aligned to the price rows: a cash rate, a roll yield). The kind is read once, when the
store is built. A rule reads a series through ``history.series``, cut at its bar, and a series whose
rows are not the price rows is refused, naming it.

Pandas loads in the function that needs it, so importing this module needs numpy alone. The returns
of `weights`, `run`, and `backtest` are a pandas DataFrame with dates as its index (or any frame
with the same ``index``, ``columns``, ``shape``, ``isna``, and ``to_numpy``).
"""

from __future__ import annotations

import csv
import dataclasses
import warnings
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray

from quant_strategies._contract import ContractResult, InputUnavailableError
from quant_strategies._protocol import (
    BuilderInput,
    Limits,
    Strategy,
    StrategyResult,
    _cut_series,
    builder_takes_input,
    target_weights,
    walk_forward,
)
from quant_toolbox.research import prices_from_returns

if TYPE_CHECKING:
    import pandas as pd

REBALANCE_CODES = ("D", "W", "M", "Q")
"""The rebalance codes a store takes: day, week, month, and quarter ends."""

# A rebalance code's length in days, and its name in a warning.
_CODE_DAYS = {"D": 1.0, "W": 7.0, "M": 31.0, "Q": 92.0}
_CODE_NAMES = {"D": "days", "W": "week ends", "M": "month ends", "Q": "quarter ends"}

Builder = Callable[..., Mapping[str, Any]]
"""A strategy's builder: prices (one row per price row) to its panels, one row per return row.

A builder whose one parameter is annotated `BuilderInput` receives that input (the prices, the
dates, the assets, and the store's named series); any other builder receives the prices alone.
"""


RUN_INPUT_KEYS = frozenset(
    {
        "closed",
        "listed",
        "cash_return",
        "funded",
        "financing_spread",
        "holding_bps",
        "periods_per_year",
        "delisting_return",
        "lag",
    }
)
"""The `walk_forward` keywords a store's ``run_inputs`` may give: how the firm runs a strategy."""

RunInputs = Callable[[str, Any], Mapping[str, Any]]
"""A store's ``run_inputs``: a strategy's name and the returns it is given, to its run keywords."""


class UnknownStrategyError(ValueError):
    """A name the store does not hold; the message lists the names it does."""


_MISSING = object()


class UnregisteredStrategyError(ValueError):
    """A strategy run under a name the store holds, with another version or other parameters."""


class RebalanceCodeError(ValueError):
    """A rebalance code that is not D, W, M, or Q."""


@dataclass(frozen=True)
class StrategyListing:
    """One strategy in a store: its name, version, convention, spec hash, and warmup."""

    name: str
    version: str
    spec_hash: str
    convention: str
    warmup: int


@dataclass(frozen=True)
class WeightsSummary:
    """The target weights a strategy gives at the last bar, with what they rest on."""

    strategy: str
    version: str
    spec_hash: str
    weights: dict[str, float]
    conventions: dict[str, str]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BacktestSummary:
    """A walk-forward backtest of a strategy over a returns table: totals, not the series."""

    strategy: str
    version: str
    spec_hash: str
    bars: int
    decisions: int
    rebalance: str
    cost_bps: float
    total_return: float
    mean_turnover: float
    total_costs: float
    conventions: dict[str, str]
    warnings: list[str] = field(default_factory=list)


def _is_deprecated_strategy(strategy: object) -> bool:
    """Whether ``strategy`` is Quant Toolbox's deprecated `Strategy`, known by module and name."""
    cls = type(strategy)
    module = getattr(cls, "__module__", "") or ""
    in_toolbox = module == "quant_toolbox" or module.startswith("quant_toolbox.")
    return in_toolbox and cls.__name__ == "Strategy"


def _accepted(strategy: Any) -> Strategy:
    """``strategy`` as a Quant Strategies `Strategy`: itself, or a deprecated Quant Toolbox one
    converted field by field with a DeprecationWarning (the store takes both until 2.0).

    Anything else is refused with `TypeError`.
    """
    if isinstance(strategy, Strategy):
        return strategy
    if not _is_deprecated_strategy(strategy):
        raise TypeError(f"a Store holds Strategy objects; got {type(strategy).__name__}.")
    name = str(getattr(strategy, "name", "?"))
    warnings.warn(
        f"strategy {name!r} is a quant_toolbox.strategies.Strategy, deprecated in 1.1.0: import "
        "Strategy from quant_strategies (Quant Strategies). The store converts it for now; it "
        "refuses the deprecated copy in 2.0.",
        DeprecationWarning,
        stacklevel=4,
    )
    limits = {
        field.name: getattr(strategy.limits, field.name)
        for field in dataclasses.fields(strategy.limits)
    }
    return Strategy(
        name=strategy.name,
        version=strategy.version,
        rule=strategy.rule,
        params=dict(strategy.params),
        limits=Limits(**limits),
        convention=strategy.convention,
        warmup=strategy.warmup,
        cost_bps=strategy.cost_bps,
    )


class Store:
    """A firm's strategies, by name, with the builders of the prepared data some of them read.

    ``strategies`` are the store's strategies, and their names must be unique. ``builders`` maps a
    strategy's name to its builder, which takes a price panel (one row per price row) and returns
    the panels the rule reads through ``history.extra``, one row per return row, as `walk_forward`
    takes them. A builder that names no strategy in the store is refused, naming it.

    ``series`` are the firm's named panels aligned to the price rows (one row per return row, plus
    the start row), such as a cash rate or a roll yield, which a builder declared with a
    `BuilderInput` parameter receives and each rule reads as ``history.series``, cut at its bar. A
    panel whose rows do not match the returns is refused, naming it. Only the strategies whose
    builder takes a `BuilderInput` receive the series and are held to their rows; the others run on
    returns of any length. Families whose series are on different calendars use one store each. A
    series may also be a function of no arguments that builds the panel when it is first needed (a
    warehouse read); `contract` reports one that raises as an unavailable input.

    ``run_inputs`` is how the firm runs its strategies: a function of a strategy's name and the
    returns it is given, returning `walk_forward`'s run keywords for those rows (``closed``,
    ``listed``, ``cash_return``, ``funded``, ``financing_spread``, ``holding_bps``,
    ``periods_per_year``, ``delisting_return``, ``lag``). `run`, and a `walk` given none of them,
    take them, so a served backtest runs as the firm's own simulation does (finding BA-145). A
    `walk` given any run keyword uses only what it is given and does not call ``run_inputs``, so
    one run never mixes two markets' inputs. Any other key is refused. `weights` calls it too and
    discards the keywords, so a function that refuses returns a strategy does not run on (another
    market's, say) refuses its target as well (finding BA-147).
    """

    def __init__(
        self,
        strategies: Iterable[Any],
        *,
        builders: Mapping[str, Builder] | None = None,
        series: Mapping[str, Any] | None = None,
        run_inputs: RunInputs | None = None,
    ) -> None:
        held = tuple(_accepted(strategy) for strategy in strategies)
        names = [strategy.name for strategy in held]
        if len(set(names)) != len(names):
            raise ValueError(f"strategy names in a Store must be unique; got {names}.")
        chosen = dict(builders or {})
        unbuilt = sorted(set(chosen) - set(names))
        if unbuilt:
            raise ValueError(
                f"builders name strategies that are not in the store: {unbuilt}. "
                f"It holds: {', '.join(names)}."
            )
        for name, builder in chosen.items():
            if not callable(builder):
                raise ValueError(f"the builder of {name!r} must be callable.")
        self._strategies = held
        self._by_name = {strategy.name: strategy for strategy in held}
        self._builders = chosen
        self._takes_input = {name: builder_takes_input(builder) for name, builder in chosen.items()}
        self._series = dict(series or {})
        if run_inputs is not None and not callable(run_inputs):
            raise TypeError("run_inputs must be a function of a strategy's name and its returns.")
        self._run_inputs = run_inputs

    @property
    def strategies(self) -> tuple[Strategy, ...]:
        """The store's strategies, in the order they were given."""
        return self._strategies

    @property
    def names(self) -> list[str]:
        """The names of the store's strategies, in order."""
        return [strategy.name for strategy in self._strategies]

    def __iter__(self) -> Iterator[Strategy]:
        """Iterate over the store's strategies, in order, as a tuple of them does."""
        return iter(self._strategies)

    def __len__(self) -> int:
        """The number of strategies in the store."""
        return len(self._strategies)

    def find(self, name: str) -> Strategy:
        """The strategy called ``name``; refuses an unknown name with the names the store holds."""
        strategy = self._by_name.get(name)
        if strategy is None:
            raise UnknownStrategyError(
                f"No strategy {name!r} in the store. It holds: {', '.join(self.names)}."
            )
        return strategy

    def check(self, strategy: Strategy) -> None:
        """Refuse ``strategy`` if the store holds its name with another spec (finding BA-58).

        A strategy's identity is its spec hash (name, version, parameters). A firm that runs
        ``dataclasses.replace(strategy, params=...)`` through `walk_forward` would simulate
        settings the store does not serve; this raises `UnregisteredStrategyError` naming the
        version or the parameters that differ. A name the store does not hold passes: nothing is
        registered for it to disagree with.
        """
        held = self._by_name.get(strategy.name)
        if held is None or held.spec_hash == strategy.spec_hash:
            return
        differences = []
        if held.version != strategy.version:
            differences.append(f"version {strategy.version!r} (registered {held.version!r})")
        ours, theirs = dict(held.params), dict(strategy.params)
        for key in sorted(set(ours) | set(theirs)):
            if ours.get(key, _MISSING) != theirs.get(key, _MISSING):
                given = theirs.get(key, "absent")
                registered = ours.get(key, "absent")
                differences.append(f"{key}={given!r} (registered {registered!r})")
        raise UnregisteredStrategyError(
            f"strategy {strategy.name!r} is run with settings the store does not serve: "
            f"{'; '.join(differences)}. Run the registered strategy (store.find(name)), or "
            "register the new settings under a new version."
        )

    def listing(self) -> list[StrategyListing]:
        """Each strategy's name, version, convention, spec hash, and warmup, in order."""
        return [
            StrategyListing(
                name=strategy.name,
                version=strategy.version,
                spec_hash=strategy.spec_hash,
                convention=strategy.convention,
                warmup=strategy.warmup,
            )
            for strategy in self._strategies
        ]

    def weights(self, name: str, returns: pd.DataFrame) -> WeightsSummary:
        """The weights ``name`` gives at the last bar of ``returns``, checked against its limits.

        The store's ``run_inputs`` are called for ``returns`` and may refuse them; their keywords
        do not change a target.
        """
        strategy = self.find(name)
        self._inputs_of(name, returns)
        values = returns.to_numpy(dtype=np.float64)
        weights = target_weights(
            strategy,
            values,
            assets=[str(column) for column in returns.columns],
            extra=self._prepared(strategy, returns),
            series=_resolved(self._series_for(strategy)),
        )
        return WeightsSummary(
            strategy=strategy.name,
            version=strategy.version,
            spec_hash=strategy.spec_hash,
            weights=weights,
            conventions={"strategy": strategy.convention},
            warnings=_missing_warnings(returns),
        )

    def run(
        self,
        name: str,
        returns: pd.DataFrame,
        *,
        cost_bps: float = 5.0,
        rebalance: str = "M",
    ) -> StrategyResult:
        """Walk ``name`` forward over ``returns``, rebalancing on each ``rebalance`` period's close.

        The result keeps the series and the bar dates, so a server can note it for a study. Its
        warnings include the store's own, on the calendar and on missing returns, and the rule's.
        The store's ``run_inputs`` apply, as in `walk`. Refuses an unknown name, or a rebalance code
        that is not D, W, M, or Q.
        """
        self.find(name)
        flags = _rebalance_flags(returns.index, rebalance)
        result = self.walk(name, returns, rebalance=flags, cost_bps=cost_bps)
        warnings = [
            *_calendar_warning(returns.index, rebalance, len(result.decisions)),
            *_missing_warnings(returns),
            *result.warnings,
        ]
        return replace(result, warnings=warnings)

    def walk(
        self,
        name: str,
        returns: pd.DataFrame,
        *,
        rebalance: str | Any = None,
        closed: Any = None,
        listed: Any = None,
        **options: Any,
    ) -> StrategyResult:
        """Walk ``name`` over ``returns`` with the store's own inputs and `walk_forward`'s options.

        This is the simulation's call: unlike ``walk_forward(store=)``, which only checks the
        strategy's identity, it also supplies what the store declares for the strategy (its
        builder's panels and its series), so the contract and the run read the same inputs. The
        dates and assets come from the frame. ``rebalance`` is a code (D, W, M, or Q), one flag per
        bar, or None for every bar. ``closed`` and ``listed`` may be frames or arrays, as
        `walk_forward` takes them. ``options`` are `walk_forward`'s other keywords (``cost_bps``,
        ``lag``, ``cash_return``, ``funded``, ``financing_spread``, ``holding_bps``,
        ``periods_per_year``, ``delisting_return``); ``extra``, ``series``, and ``store`` are the
        store's and are refused here. Given no run keyword (`RUN_INPUT_KEYS`, None counting as not
        given), the walk takes the store's ``run_inputs``; given any, it uses only those given.
        """
        given = {"extra", "series", "store", "dates", "assets"} & set(options)
        if given:
            raise TypeError(
                f"Store.walk supplies {', '.join(sorted(given))} itself; call walk_forward "
                "directly to pass your own."
            )
        strategy = self.find(name)
        flags: Any = rebalance
        if isinstance(rebalance, str):
            flags = _rebalance_flags(returns.index, rebalance)
        passed = {"closed": closed, "listed": listed, **options}
        inputs: dict[str, Any] = {key: value for key, value in passed.items() if value is not None}
        if RUN_INPUT_KEYS.isdisjoint(inputs):
            inputs = {**self._inputs_of(name, returns), **inputs}
        closed, listed = inputs.pop("closed", None), inputs.pop("listed", None)
        return walk_forward(
            strategy,
            returns.to_numpy(dtype=np.float64),
            dates=[day.date() for day in _datetimes(returns.index)],
            assets=[str(column) for column in returns.columns],
            rebalance=flags,
            extra=self._prepared(strategy, returns),
            series=_resolved(self._series_for(strategy)),
            store=self,
            closed=_mask(closed),
            listed=_mask(listed),
            **inputs,
        )

    def backtest(
        self,
        name: str,
        returns: pd.DataFrame,
        *,
        cost_bps: float = 5.0,
        rebalance: str = "M",
    ) -> BacktestSummary:
        """`run`'s totals: the figures a command line prints, without the series."""
        result = self.run(name, returns, cost_bps=cost_bps, rebalance=rebalance)
        net = np.nan_to_num(result.backtest.net, nan=0.0)
        turnover = result.backtest.turnover
        return BacktestSummary(
            strategy=result.name,
            version=result.version,
            spec_hash=result.spec_hash,
            bars=int(returns.shape[0]),
            decisions=len(result.decisions),
            rebalance=rebalance,
            cost_bps=float(cost_bps),
            total_return=float(np.prod(1.0 + net) - 1.0),
            mean_turnover=float(np.nanmean(turnover)) if turnover.size else 0.0,
            total_costs=float(np.nansum(result.backtest.costs)),
            conventions=result.conventions,
            warnings=result.warnings,
        )

    def contract(self, name: str) -> ContractResult:
        """The contract of ``name``, at levels 1 and 2, or an AssertionError naming what failed.

        Level 1 is the mechanics on generated data (`assert_strategy_contract`). Level 2 runs level
        1's look-ahead, determinism, limits, and warm-up checks on the exact series the store
        declares for the strategy, so a strategy that reads series is checked on them, not on a
        stand-in. A strategy that declares no series has no inputs beyond level 1's, and the result
        says so (levels ``(1,)``). Neither level is level 3, the firm's own economics tests, which
        nothing here establishes. A declared series that cannot be built (a function that raises)
        is `InputUnavailableError`: level 2 not run, never a pass and never a silent skip. Refuses
        an unknown name.
        """
        from quant_strategies.testing import assert_strategy_contract, contract_on_declared_inputs

        strategy = self.find(name)
        builder = self._builders.get(name)
        declared = self._declared_series(strategy)
        one = assert_strategy_contract(strategy, extra=builder, series=declared)
        if declared is None:
            return ContractResult(
                strategy=name,
                levels=(1,),
                message=(
                    f"{one.message} Level 2 had no inputs to check: {name!r} declares no series "
                    "in the store."
                ),
            )
        try:
            notes = contract_on_declared_inputs(
                strategy, extra=builder, assets=None, series=declared
            )
        except InputUnavailableError as error:
            error.level_one = one
            raise
        return ContractResult(
            strategy=name,
            levels=(1, 2),
            message=(
                f"Strategy {name!r} passes level 1 (mechanics, on generated data) and level 2 "
                "(look-ahead, determinism, limits, and warm-up on the store's declared series: "
                f"{', '.join(sorted(declared))}). Level 3, the economics, is the firm's own "
                "known-answer tests and is not established here." + "".join(f" {n}" for n in notes)
            ),
        )

    def _inputs_of(self, name: str, returns: Any) -> dict[str, Any]:
        """The store's run keywords for ``name`` on ``returns``; an unknown key is refused."""
        if self._run_inputs is None:
            return {}
        inputs = dict(self._run_inputs(name, returns))
        unknown = sorted(set(inputs) - RUN_INPUT_KEYS)
        if unknown:
            raise TypeError(
                f"run_inputs gave {', '.join(unknown)}; it may give only "
                f"{', '.join(sorted(RUN_INPUT_KEYS))}."
            )
        return inputs

    def _declared_series(self, strategy: Strategy) -> dict[str, Any] | None:
        """The series ``strategy`` reads, built, or None; one that cannot be built is named."""
        names = self._series_for(strategy)
        if names is None:
            return None
        built: dict[str, Any] = {}
        for key, value in names.items():
            try:
                built[key] = value() if callable(value) else value
            except InputUnavailableError:
                raise
            except Exception as error:
                raise InputUnavailableError(
                    strategy.name,
                    key,
                    f"{type(error).__name__}: {error}; level 1 was not run either, because the "
                    "strategy's builder reads it",
                ) from error
        return built

    def _series_for(self, strategy: Strategy) -> dict[str, Any] | None:
        """The store's series if ``strategy``'s builder takes a `BuilderInput`, else None.

        Only a strategy that reads the series is held to their rows, so a store's other strategies
        run on returns of any length (finding BA-110 of the second Brackwater round).
        """
        if not self._series or not self._takes_input.get(strategy.name, False):
            return None
        return self._series

    def _inputs_for(
        self,
        strategy: Strategy,
        returns: Any,
        dates: Sequence[Any] | None,
        assets: Sequence[object] | None,
    ) -> tuple[dict[str, NDArray[np.float64]] | None, dict[str, Any] | None]:
        """The builder's panels and the series the store gives ``strategy`` over ``returns``."""
        if strategy.name not in self._builders and self._series_for(strategy) is None:
            return None, None
        import pandas

        values = np.asarray(returns, dtype=np.float64)
        index = pandas.RangeIndex(values.shape[0]) if dates is None else pandas.Index(list(dates))
        columns = None if assets is None else [str(asset) for asset in assets]
        frame = pandas.DataFrame(values, index=index, columns=columns)
        return self._prepared(strategy, frame), _resolved(self._series_for(strategy))

    def _prepared(
        self, strategy: Strategy, returns: pd.DataFrame
    ) -> dict[str, NDArray[np.float64]] | None:
        """The panels of ``strategy``'s builder, on the prices of ``returns``; None if it has none.

        The prices are a wealth index from 1.0 that compounds the returns (`prices_from_returns`): a
        missing return leaves its price missing (NaN) on that bar, and the next return compounds
        from the last price before the gap. Nothing is priced across a gap as if it were zero. A
        builder that takes a `BuilderInput` also gets the dates and the store's series, which are
        refused first if their rows do not match the price rows.
        """
        builder = self._builders.get(strategy.name)
        if builder is None:
            return None
        values = returns.to_numpy(dtype=np.float64)
        prices = prices_from_returns(values)
        if self._takes_input[strategy.name]:
            series = _cut_series(_resolved(self._series), prices.shape[0])
            built = builder(
                BuilderInput(
                    prices=prices,
                    dates=tuple(day.date() for day in _datetimes(returns.index)),
                    assets=tuple(str(column) for column in returns.columns),
                    series=series,
                )
            )
        else:
            built = builder(prices)
        return {name: np.asarray(panel, dtype=np.float64) for name, panel in built.items()}


def _mask(flags: Any) -> Any:
    """A boolean mask as an array: a frame or series gives its values; None stays None."""
    if flags is None:
        return None
    return np.asarray(flags.to_numpy() if hasattr(flags, "to_numpy") else flags, dtype=bool)


def _resolved(series: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The series with each function of no arguments called: a panel is built when first needed."""
    if series is None:
        return None
    return {name: value() if callable(value) else value for name, value in series.items()}


def read_returns(path: Path) -> pd.DataFrame:
    """Read a returns file: dates in the first column, one numeric column per asset.

    A header that repeats an asset's name is refused, naming it: pandas would rename the repeat
    (``NAME.1``) and hold it as a further asset with its own weight.
    """
    import pandas

    with path.open(newline="", encoding="utf-8") as handle:
        header = next(csv.reader(handle), [])
    counts = Counter(header[1:])
    repeated = [name for name in header[1:] if counts[name] > 1]
    if repeated:
        raise ValueError(
            f"{path} repeats the column {repeated[0]!r}: each asset needs one column, and a repeat "
            "would be read as a further asset. Remove the repeat or rename it."
        )
    frame = pandas.read_csv(path, index_col=0, parse_dates=True)
    numeric = frame.apply(pandas.to_numeric, errors="coerce")
    if numeric.isna().all(axis=None) or len(numeric.columns) == 0:
        raise ValueError(f"{path} has no numeric columns of returns.")
    return numeric


def _datetimes(index: Any) -> Any:
    """The index as a DatetimeIndex, converting its values with pandas."""
    import pandas

    return pandas.DatetimeIndex(pandas.to_datetime(index))


def _rebalance_flags(index: Any, rebalance: str) -> NDArray[np.bool_]:
    """One flag per bar: True on the last bar of each ``rebalance`` period (D, W, M, or Q)."""
    if rebalance not in REBALANCE_CODES:
        codes = ", ".join(REBALANCE_CODES)
        raise RebalanceCodeError(f"rebalance must be one of {codes}; got {rebalance!r}.")
    periods = _datetimes(index).to_period(rebalance)
    return np.append(periods[1:] != periods[:-1], True)


def _spacing_code(index: Any) -> str:
    """The rebalance code closest to the table's typical gap between bars: D, W, M, or Q."""
    dates = _datetimes(index)
    if len(dates) < 2:
        return "D"
    gap_days = float(np.median(np.diff(dates.asi8)) / 86_400e9)
    for code, days in (("D", 2.0), ("W", 10.0), ("M", 45.0)):
        if gap_days <= days:
            return code
    return "Q"


def _calendar_warning(index: Any, rebalance: str, decisions: int) -> list[str]:
    """A warning when the rebalance code is at least twice as coarse as the table's bar spacing."""
    finest = _spacing_code(index)
    if _CODE_DAYS[rebalance] < 2.0 * _CODE_DAYS[finest]:
        return []
    bars = len(index)
    return [
        f"rebalance {rebalance!r}: decided on {decisions} {_CODE_NAMES[rebalance]} of {bars} bars; "
        f"pass rebalance={finest!r} to decide every bar"
    ]


def _missing_warnings(returns: pd.DataFrame) -> list[str]:
    """A warning naming the assets with missing returns, which are passed as NaN, never as zero."""
    missing = returns.isna()
    cells = int(missing.to_numpy().sum())
    if not cells:
        return []
    columns = [str(column) for column in returns.columns[missing.any(axis=0)]]
    shown = ", ".join(columns[:5]) + (", ..." if len(columns) > 5 else "")
    return [
        f"returns: {len(columns)} of {returns.shape[1]} columns have missing values "
        f"({cells} cells), passed as NaN, never as zero: {shown}"
    ]
