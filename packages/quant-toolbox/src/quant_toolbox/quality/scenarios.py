"""Seeded datasets, each with one known problem planted, and the findings the checks must report.

They describe no real fund: the assets are ASSET01 to ASSET04. A firm runs them to see what each
check catches, and to test its own checks the same way: `run` returns the report, and `expected`
holds the (check, column) pairs it must contain and nothing else. Every dataset comes from a fixed
seed, so a run is the same each time. The ``clean_`` datasets have no problem and no calendar, so
the calendar checks have nothing to say about them.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.data import Table, as_calendar, business_days
from quant_toolbox.quality._checks import run_checks
from quant_toolbox.quality._long import check_model, check_restatements
from quant_toolbox.quality._model import QualityConfig, QualityReport, Subject


@dataclass(frozen=True)
class Scenario:
    """A named dataset with a planted problem, and the (check, column) pairs it must produce.

    ``subject`` builds the wide dataset itself, for a scenario that is one wide table checked with
    the default thresholds, so the same data can be served and checked another way; it is None for
    a scenario that compares sources, checks a long table, or sets its own thresholds.
    """

    name: str
    description: str
    run: Callable[[QualityConfig], QualityReport]
    expected: frozenset[tuple[str, str]]
    subject: Callable[[], Subject] | None = None


SCENARIOS: dict[str, Scenario] = {}
"""Quality: checks a dataset before any metric reads it, and reports every problem it finds.

A `Subject` is a wide table as it arrived, before it becomes a `data.Table`, so repeated or
backward dates can still be named. `run_checks` runs the built-in `CHECKS` (or a chosen few, or
a firm's own `Check`s) with the thresholds of a `QualityConfig` and returns a `QualityReport`:
`Finding`s with a check, a `notify.Severity`, a column, dates, and a sentence. A check never
changes the data. `QualityReport.to_notice` turns a report into a `notify.Notice` whose key
changes only when the problems do, so a scheduled job alerts once per new problem.

`quant_toolbox.quality.scenarios` holds seeded datasets with one planted problem each and the
findings they must produce.
"""

ASSETS = ("ASSET01", "ASSET02", "ASSET03")
FOUR_ASSETS = (*ASSETS, "ASSET04")
ROWS = 250


def _add(
    name: str,
    description: str,
    expected: Iterable[tuple[str, str]],
    run: Callable[[QualityConfig], QualityReport],
    *,
    subject: Callable[[], Subject] | None = None,
) -> None:
    SCENARIOS[name] = Scenario(name, description, run, frozenset(expected), subject)


def _returns(seed: int, rows: int = ROWS, columns: int = len(ASSETS)) -> FloatArray:
    """Daily returns with 1% volatility."""
    return np.random.default_rng(seed).normal(0.0, 0.01, size=(rows, columns))


def _prices_from(returns: FloatArray) -> FloatArray:
    """Prices that start at 100 and move by ``returns``."""
    return np.asarray(100.0 * np.cumprod(1.0 + returns, axis=0), dtype=np.float64)


def _weights(seed: int, rows: int = ROWS) -> FloatArray:
    """Long-only weights that sum to one on every date."""
    return np.random.default_rng(seed).dirichlet(np.ones(len(FOUR_ASSETS)), size=rows)


def _clean_returns_subject() -> Subject:
    subject = Subject("clean_returns", business_days(ROWS), ASSETS, _returns(1))
    return subject


def _clean_returns(config: QualityConfig) -> QualityReport:
    return run_checks(_clean_returns_subject(), config=config)


def _clean_prices_subject() -> Subject:
    prices = _prices_from(_returns(2))
    subject = Subject("clean_prices", business_days(ROWS), ASSETS, prices, kind="prices")
    return subject


def _clean_prices(config: QualityConfig) -> QualityReport:
    return run_checks(_clean_prices_subject(), config=config)


def _clean_weights_subject() -> Subject:
    subject = Subject(
        "clean_weights", business_days(ROWS), FOUR_ASSETS, _weights(3), kind="weights"
    )
    return subject


def _clean_weights(config: QualityConfig) -> QualityReport:
    return run_checks(_clean_weights_subject(), config=config)


def _duplicate_dates_subject() -> Subject:
    days = business_days(ROWS)
    dates = [*days[:100], days[99], *days[100:]]
    subject = Subject("duplicate_dates", dates, ASSETS, _returns(4, rows=len(dates)))
    return subject


def _duplicate_dates(config: QualityConfig) -> QualityReport:
    return run_checks(_duplicate_dates_subject(), config=config)


def _unordered_dates_subject() -> Subject:
    days = business_days(ROWS)
    days[100], days[101] = days[101], days[100]
    subject = Subject("unordered_dates", days, ASSETS, _returns(5))
    return subject


def _unordered_dates(config: QualityConfig) -> QualityReport:
    return run_checks(_unordered_dates_subject(), config=config)


def _holiday_rows_subject() -> Subject:
    days = business_days(ROWS)
    calendar = as_calendar(None, days[0], days[-1], holidays=[days[120]])
    subject = Subject("holiday_rows", days, ASSETS, _returns(6), calendar=calendar)
    return subject


def _holiday_rows(config: QualityConfig) -> QualityReport:
    return run_checks(_holiday_rows_subject(), config=config)


def _missing_session_subject() -> Subject:
    days = business_days(ROWS)
    calendar = as_calendar(None, days[0], days[-1])
    dates = [*days[:120], *days[121:]]
    subject = Subject(
        "missing_session", dates, ASSETS, _returns(7, rows=len(dates)), calendar=calendar
    )
    return subject


def _missing_session(config: QualityConfig) -> QualityReport:
    return run_checks(_missing_session_subject(), config=config)


def _late_feed_subject() -> Subject:
    days = business_days(ROWS)
    returns = _returns(8)
    returns[-30:, 1] = np.nan  # ASSET02 stopped reporting 30 sessions before the as-of date
    subject = Subject("late_feed", days, ASSETS, returns, as_of=days[-1])
    return subject


def _late_feed(config: QualityConfig) -> QualityReport:
    return run_checks(_late_feed_subject(), config=config)


def _percent_returns_subject() -> Subject:
    returns = _returns(9)
    returns[:, 0] *= 100.0  # ASSET01 arrived as percentages
    subject = Subject("percent_returns", business_days(ROWS), ASSETS, returns)
    return subject


def _percent_returns(config: QualityConfig) -> QualityReport:
    return run_checks(_percent_returns_subject(), config=config)


def _missing_values_subject() -> Subject:
    returns = _returns(10)
    returns[100, 0] = np.nan
    subject = Subject("missing_values", business_days(ROWS), ASSETS, returns)
    return subject


def _missing_values(config: QualityConfig) -> QualityReport:
    return run_checks(_missing_values_subject(), config=config)


def _stale_prices_subject() -> Subject:
    prices = _prices_from(_returns(11))
    prices[100:106, 0] = prices[99, 0]  # ASSET01 held its price for six sessions
    subject = Subject("stale_prices", business_days(ROWS), ASSETS, prices, kind="prices")
    return subject


def _stale_prices(config: QualityConfig) -> QualityReport:
    return run_checks(_stale_prices_subject(), config=config)


def _stale_returns_subject() -> Subject:
    returns = _returns(12)
    returns[50:56, 2] = 0.0  # ASSET03 returned exactly zero for six sessions
    subject = Subject("stale_returns", business_days(ROWS), ASSETS, returns)
    return subject


def _stale_returns(config: QualityConfig) -> QualityReport:
    return run_checks(_stale_returns_subject(), config=config)


def _fat_finger_outlier_subject() -> Subject:
    returns = _returns(13)
    returns[120, 1] = 0.5  # a 50% move typed as a return
    subject = Subject("fat_finger_outlier", business_days(ROWS), ASSETS, returns)
    return subject


def _fat_finger_outlier(config: QualityConfig) -> QualityReport:
    return run_checks(_fat_finger_outlier_subject(), config=config)


def _constant_column_subject() -> Subject:
    returns = _returns(14)
    returns[:, 2] = 0.01  # a placeholder fill
    subject = Subject("constant_column", business_days(ROWS), ASSETS, returns)
    return subject


def _constant_column(config: QualityConfig) -> QualityReport:
    return run_checks(_constant_column_subject(), config=config)


def _universe_coverage_drop_subject() -> Subject:
    returns = _returns(15)
    returns[:10, 1:] = np.nan  # two of three assets have no data at the start
    subject = Subject("universe_coverage_drop", business_days(ROWS), ASSETS, returns)
    return subject


def _universe_coverage_drop(config: QualityConfig) -> QualityReport:
    return run_checks(_universe_coverage_drop_subject(), config=config)


def _duplicate_column_subject() -> Subject:
    returns = _returns(17)
    repeated = np.column_stack(
        [returns, returns[:, 0]]
    )  # ASSET01 filed twice, as pandas renames it
    subject = Subject("duplicate_column", business_days(ROWS), (*ASSETS, "ASSET01.1"), repeated)
    return subject


def _duplicate_column(config: QualityConfig) -> QualityReport:
    return run_checks(_duplicate_column_subject(), config=config)


def _negative_price_subject() -> Subject:
    prices = _prices_from(_returns(16))
    prices[60, 1] = -1.5  # a negative price in the feed
    subject = Subject("negative_price", business_days(ROWS), ASSETS, prices, kind="prices")
    return subject


def _negative_price(config: QualityConfig) -> QualityReport:
    return run_checks(_negative_price_subject(), config=config)


def _unadjusted_split_subject() -> Subject:
    returns = _returns(17)
    returns[120, 0] = 0.0  # the day before the split is flat, so the ratio is exactly the split
    prices = _prices_from(returns)
    prices[120:, 0] /= 2.0  # a two-for-one split that the feed did not adjust
    subject = Subject("unadjusted_split", business_days(ROWS), ASSETS, prices, kind="prices")
    return subject


def _unadjusted_split(config: QualityConfig) -> QualityReport:
    return run_checks(_unadjusted_split_subject(), config=config)


def _renamed_asset_subject() -> Subject:
    returns = _returns(21)
    cut = ROWS // 2
    values = np.column_stack([returns, returns[:, 0]])  # ASSET01 under its old id, then its new one
    values[cut + 1 :, 0] = np.nan  # ASSET01 ends on row cut
    values[: cut + 1, 3] = np.nan  # ASSET01N starts the row after
    subject = Subject("renamed_asset", business_days(ROWS), (*ASSETS, "ASSET01N"), values)
    return subject


def _renamed_asset(config: QualityConfig) -> QualityReport:
    return run_checks(_renamed_asset_subject(), config=config)


def _scattered_zeros_subject() -> Subject:
    returns = _returns(22)
    hits = np.random.default_rng(23).random(ROWS) < 0.05
    returns[hits, 1] = 0.0  # ASSET02 is filed 0 where the value is missing
    returns[60, :] = 0.0  # a market closure: every asset is flat that day, which is real
    subject = Subject("scattered_zeros", business_days(ROWS), ASSETS, returns)
    return subject


def _scattered_zeros(config: QualityConfig) -> QualityReport:
    return run_checks(_scattered_zeros_subject(), config=config)


def _over_leveraged_book_subject() -> Subject:
    weights = _weights(18)
    weights[100, :] = 0.9  # gross 3.6 and net 3.6 on one date
    subject = Subject(
        "over_leveraged_book", business_days(ROWS), FOUR_ASSETS, weights, kind="weights"
    )
    return subject


def _over_leveraged_book(config: QualityConfig) -> QualityReport:
    return run_checks(_over_leveraged_book_subject(), config=config)


def _vendor_mismatch_subject() -> Subject:
    days = business_days(ROWS)
    returns = _returns(19)
    other = returns.copy()
    other[50:53, 1] += 0.01  # the second vendor's ASSET02 differs on three dates
    reference = Table(list(days), list(ASSETS), other)
    subject = Subject("vendor_mismatch", days, ASSETS, returns, reference=reference)
    return subject


def _vendor_mismatch(config: QualityConfig) -> QualityReport:
    return run_checks(_vendor_mismatch_subject(), config=config)


def _returns_disagree_with_prices_subject() -> Subject:
    days = business_days(ROWS)
    prices = _prices_from(_returns(20))
    returns = prices[1:] / prices[:-1] - 1.0
    returns[79, 0] += 0.002  # the return on one date is off from its prices
    price_table = Table(list(days), list(ASSETS), prices)
    subject = Subject("returns_disagree_with_prices", days[1:], ASSETS, returns, prices=price_table)
    return subject


def _returns_disagree_with_prices(config: QualityConfig) -> QualityReport:
    return run_checks(_returns_disagree_with_prices_subject(), config=config)


def _missing_column_in_holdings(config: QualityConfig) -> QualityReport:
    columns: dict[str, Sequence[Any]] = {
        "book": ["BOOK1", "BOOK1"],
        "instrument": ["ASSET01", "ASSET02"],
        "date": [dt.date(2026, 1, 2), dt.date(2026, 1, 2)],
        "currency": ["USD", "USD"],
    }  # no quantity, market value, or weight: nothing says what was held
    return check_model("holdings", columns, name="missing_column_in_holdings")


def _restated_nav(config: QualityConfig) -> QualityReport:
    days = business_days(ROWS)
    rows = [
        {"entity": "FUND01", "date": days[10], "as_of": days[11], "value": 0.0100},
        {"entity": "FUND01", "date": days[10], "as_of": days[40], "value": 0.0130},
        {"entity": "FUND02", "date": days[10], "as_of": days[11], "value": 0.0200},
        {"entity": "FUND02", "date": days[10], "as_of": days[40], "value": 0.0200},
    ]
    return check_restatements(rows, config=config, name="restated_nav")


def _everything_wrong_subject() -> Subject:
    days = business_days(ROWS)
    dates = [*days[:100], days[99], *days[100:]]
    returns = _returns(22, rows=len(dates))
    returns[:, 0] *= 100.0  # percentages
    returns[100, 1] = np.nan  # a gap in the middle of ASSET02
    returns[:, 2] = 0.01  # a placeholder
    subject = Subject("everything_wrong", dates, ASSETS, returns)
    return subject


def _everything_wrong(config: QualityConfig) -> QualityReport:
    return run_checks(_everything_wrong_subject(), config=config)


def _fat_finger_price_subject() -> Subject:
    prices = _prices_from(_returns(30))
    prices[140, 2] *= 1.5  # a price typed half as large again, for one day
    subject = Subject("fat_finger_price", business_days(ROWS), ASSETS, prices, kind="prices")
    return subject


def _fat_finger_price(config: QualityConfig) -> QualityReport:
    return run_checks(_fat_finger_price_subject(), config=config)


def _expired_contract_subject() -> Subject:
    days = business_days(ROWS)
    prices = _prices_from(_returns(31))
    prices[180:, 0] = np.nan  # ASSET01 expired; it is not late, it is over
    subject = Subject(
        "expired_contract",
        days,
        ASSETS,
        prices,
        kind="prices",
        as_of=days[-1],
        lifetimes={"ASSET01": (None, days[179])},
    )
    return subject


def _expired_contract(config: QualityConfig) -> QualityReport:
    return run_checks(_expired_contract_subject(), config=config)


def _listing_ramp_subject() -> Subject:
    days = business_days(ROWS)
    returns = _returns(32, columns=len(FOUR_ASSETS))
    returns[:120, 2:] = np.nan  # ASSET03 and ASSET04 listed halfway through
    lifetimes = {"ASSET03": (days[120], None), "ASSET04": (days[120], None)}
    subject = Subject("listing_ramp", days, FOUR_ASSETS, returns, lifetimes=lifetimes)
    return subject


def _listing_ramp(config: QualityConfig) -> QualityReport:
    return run_checks(_listing_ramp_subject(), config=config)


def _log_returns(config: QualityConfig) -> QualityReport:
    days = business_days(ROWS)
    prices = _prices_from(_returns(33))
    returns = np.log(prices[1:] / prices[:-1])
    price_table = Table(list(days), list(ASSETS), prices)
    subject = Subject("log_returns", days[1:], ASSETS, returns, prices=price_table)
    return run_checks(subject, config=replace(config, return_basis="log"))


def _slow_publisher_subject() -> Subject:
    days = business_days(ROWS)
    returns = _returns(34, columns=len(FOUR_ASSETS))
    returns[-30:, 1] = np.nan  # ASSET02 publishes 30 sessions late, as agreed
    returns[-30:, 2] = np.nan  # ASSET03 is late with no such allowance
    subject = Subject(
        "slow_publisher", days, FOUR_ASSETS, returns, as_of=days[-1], late_periods={"ASSET02": 35.0}
    )
    return subject


def _slow_publisher(config: QualityConfig) -> QualityReport:
    return run_checks(_slow_publisher_subject(), config=config)


def _concentrated_position(config: QualityConfig) -> QualityReport:
    balanced = np.random.default_rng(35).dirichlet(np.full(len(FOUR_ASSETS), 50.0), size=ROWS)
    weights = np.asarray(balanced, dtype=np.float64)  # each near 25%, far from the cap
    weights[200] = [0.55, 0.15, 0.15, 0.15]  # ASSET01 above a 40% cap on one date
    subject = Subject(
        "concentrated_position", business_days(ROWS), FOUR_ASSETS, weights, kind="weights"
    )
    return run_checks(subject, config=replace(config, max_position=0.4))


def _benchmark_short_of_one_subject() -> Subject:
    weights = _weights(36)
    weights[60] *= 0.98  # a constituent file that lost 2% of the index on one date
    subject = Subject(
        "benchmark_short_of_one",
        business_days(ROWS),
        FOUR_ASSETS,
        weights,
        kind="weights",
        target_sum=1.0,
    )
    return subject


def _benchmark_short_of_one(config: QualityConfig) -> QualityReport:
    return run_checks(_benchmark_short_of_one_subject(), config=config)


def _two_markets_subject() -> Subject:
    days = business_days(ROWS)
    returns = _returns(37)
    returns[[40, 90], 2] = np.nan  # ASSET03 trades in a market closed on those two days
    returns[150, 1] = np.nan  # ASSET02's market was open: a real gap
    tokyo = as_calendar(None, days[0], days[-1], holidays=[days[40], days[90]])
    subject = Subject("two_markets", days, ASSETS, returns, calendars={"ASSET03": tokyo})
    return subject


def _two_markets(config: QualityConfig) -> QualityReport:
    return run_checks(_two_markets_subject(), config=config)


def _overnight_flip(config: QualityConfig) -> QualityReport:
    balanced = np.random.default_rng(38).dirichlet(np.full(len(FOUR_ASSETS), 50.0), size=ROWS)
    weights = np.asarray(balanced, dtype=np.float64)  # small daily drift around 25% each
    weights[150] = [0.70, 0.10, 0.10, 0.10]  # a broken signal moves the book overnight
    subject = Subject("overnight_flip", business_days(ROWS), FOUR_ASSETS, weights, kind="weights")
    return run_checks(subject, config=replace(config, max_turnover=0.5))


_add(
    "clean_returns",
    "Three assets of daily returns with 1% volatility, with nothing wrong.",
    set(),
    _clean_returns,
    subject=_clean_returns_subject,
)
_add(
    "clean_prices",
    "Three random-walk price series from 100, with nothing wrong.",
    set(),
    _clean_prices,
    subject=_clean_prices_subject,
)
_add(
    "clean_weights",
    "Four long-only weights that sum to one on every date, with nothing wrong.",
    set(),
    _clean_weights,
    subject=_clean_weights_subject,
)
_add(
    "duplicate_dates",
    "One date appears on two rows.",
    {("duplicate_dates", "")},
    _duplicate_dates,
    subject=_duplicate_dates_subject,
)
_add(
    "unordered_dates",
    "Two rows are out of order, so the dates run backwards once.",
    {("unordered_dates", "")},
    _unordered_dates,
    subject=_unordered_dates_subject,
)
_add(
    "holiday_rows",
    "A row is dated on a day the calendar has no session.",
    {("off_calendar", "")},
    _holiday_rows,
    subject=_holiday_rows_subject,
)
_add(
    "missing_session",
    "A session of the calendar has no row.",
    {("missing_sessions", "")},
    _missing_session,
    subject=_missing_session_subject,
)
_add(
    "late_feed",
    "ASSET02's last value is 30 sessions before the as-of date.",
    {("late", "ASSET02"), ("early_end", "ASSET02")},
    _late_feed,
    subject=_late_feed_subject,
)
_add(
    "percent_returns",
    "ASSET01's returns are in percent, so they are 100 times too large.",
    {("percent_units", "ASSET01")},
    _percent_returns,
    subject=_percent_returns_subject,
)
_add(
    "missing_values",
    "ASSET01 has a gap in the middle of its history.",
    {("missing_values", "ASSET01")},
    _missing_values,
    subject=_missing_values_subject,
)
_add(
    "stale_prices",
    "ASSET01's price is unchanged for seven rows in a row.",
    {("stale_values", "ASSET01")},
    _stale_prices,
    subject=_stale_prices_subject,
)
_add(
    "stale_returns",
    "ASSET03 returns exactly zero for six sessions in a row.",
    {("stale_values", "ASSET03")},
    _stale_returns,
    subject=_stale_returns_subject,
)
_add(
    "fat_finger_outlier",
    "ASSET02 has one return of 50%, far outside its usual range.",
    {("outliers", "ASSET02")},
    _fat_finger_outlier,
    subject=_fat_finger_outlier_subject,
)
_add(
    "constant_column",
    "ASSET03 is 0.01 on every row, a placeholder fill.",
    {("constant_column", "ASSET03")},
    _constant_column,
    subject=_constant_column_subject,
)
_add(
    "universe_coverage_drop",
    "The first ten dates have one asset of three with data; ASSET02 and ASSET03 start late.",
    {("coverage_drop", ""), ("late_start", "ASSET02"), ("late_start", "ASSET03")},
    _universe_coverage_drop,
    subject=_universe_coverage_drop_subject,
)
_add(
    "duplicate_column",
    "ASSET01 is filed twice: its repeat is named ASSET01.1, as pandas renames a repeated header.",
    {("duplicate_column", "ASSET01.1")},
    _duplicate_column,
    subject=_duplicate_column_subject,
)
_add(
    "renamed_asset",
    "ASSET01 ends on one date and ASSET01N starts the next: one asset under two identifiers.",
    {("id_change", "ASSET01")},
    _renamed_asset,
    subject=_renamed_asset_subject,
)
_add(
    "scattered_zeros",
    "ASSET02 has about 5% zero returns that are missing values filed as 0; a closure is not.",
    {("zeros_for_missing", "ASSET02")},
    _scattered_zeros,
    subject=_scattered_zeros_subject,
)
_add(
    "negative_price",
    "ASSET02 has a price below zero.",
    {("nonpositive_prices", "ASSET02")},
    _negative_price,
    subject=_negative_price_subject,
)
_add(
    "unadjusted_split",
    "ASSET01 halves on one date, a two-for-one split the feed did not adjust.",
    {("split_like", "ASSET01")},
    _unadjusted_split,
    subject=_unadjusted_split_subject,
)
_add(
    "over_leveraged_book",
    "One date has gross and net exposure of 3.6 against limits of 2 and 1.",
    {("leverage", "")},
    _over_leveraged_book,
    subject=_over_leveraged_book_subject,
)
_add(
    "vendor_mismatch",
    "A second vendor's ASSET02 differs from ours on three dates.",
    {("source_mismatch", "ASSET02")},
    _vendor_mismatch,
    subject=_vendor_mismatch_subject,
)
_add(
    "returns_disagree_with_prices",
    "ASSET01's return on one date is off from the change in its prices.",
    {("price_return_mismatch", "ASSET01")},
    _returns_disagree_with_prices,
    subject=_returns_disagree_with_prices_subject,
)
_add(
    "missing_column_in_holdings",
    "A holdings table has no quantity column.",
    {("schema", "")},
    _missing_column_in_holdings,
)
_add(
    "restated_nav",
    "FUND01's NAV return for one date is restated from 1.00% to 1.30% in a later vintage.",
    {("restatement", "FUND01")},
    _restated_nav,
)
_add(
    "everything_wrong",
    "Four problems at once: a repeated date, percentages, a gap, and a placeholder column.",
    {
        ("duplicate_dates", ""),
        ("percent_units", "ASSET01"),
        ("missing_values", "ASSET02"),
        ("constant_column", "ASSET03"),
    },
    _everything_wrong,
    subject=_everything_wrong_subject,
)
_add(
    "fat_finger_price",
    "ASSET03's price is typed 1.5 times too large for one day.",
    {("price_jumps", "ASSET03")},
    _fat_finger_price,
    subject=_fat_finger_price_subject,
)
_add(
    "expired_contract",
    "ASSET01 expired 70 sessions before the as-of date; with its lifetime stated, it is not late.",
    set(),
    _expired_contract,
    subject=_expired_contract_subject,
)
_add(
    "listing_ramp",
    "ASSET03 and ASSET04 list halfway through; with lifetimes stated, coverage does not drop.",
    set(),
    _listing_ramp,
    subject=_listing_ramp_subject,
)
_add(
    "log_returns",
    "Returns are log changes of the prices; with return_basis log, they agree.",
    set(),
    _log_returns,
)
_add(
    "slow_publisher",
    "ASSET02 and ASSET03 stop 30 sessions early; only ASSET02 is allowed 35 periods.",
    {("late", "ASSET03"), ("early_end", "ASSET03")},
    _slow_publisher,
    subject=_slow_publisher_subject,
)
_add(
    "concentrated_position",
    "ASSET01 holds 55% on one date against a 40% cap.",
    {("position_limit", "ASSET01")},
    _concentrated_position,
)
_add(
    "benchmark_short_of_one",
    "Benchmark weights add up to 0.98 on one date.",
    {("weights_sum", "")},
    _benchmark_short_of_one,
    subject=_benchmark_short_of_one_subject,
)
_add(
    "two_markets",
    "ASSET03's gaps fall on its own market's holidays; ASSET02's one gap is real.",
    {("missing_values", "ASSET02")},
    _two_markets,
    subject=_two_markets_subject,
)
_add(
    "overnight_flip",
    "The book moves about 80% of its weight overnight, and back, against a 50% turnover limit.",
    {("turnover", "")},
    _overnight_flip,
)
