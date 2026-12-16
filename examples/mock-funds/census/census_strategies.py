"""The census funds' strategies: one rule per fund, in that fund's own habit, with its mandate.

This is the funds' side, like ``census_build.py``: it imports numpy and ``quant_toolbox.strategies``
(and the standard library to read ``funds.toml``), nothing of the platform. For each fund it writes,
under ``<root>/<slug>/``:

- ``<slug>_strategy.py``: a module that defines ``rule`` and ends in ``STRATEGY = Strategy(...)``;
- ``mandate.toml``: the fund's limits, rebalance calendar and convention, as its mandate says.

The habit follows the fund's ``frequency`` (lookback and rebalance calendar), its ``kind`` (which
rule it runs: trend, inverse volatility, equal weight, cross-sectional momentum, or reversal), its
``quirks`` (long and short, leverage), and whether it has sectors (equity funds carry a sector cap).

``PLANTED`` lists the 30 faults, 10 leaks, 10 limit breaches and 10 defects the contract names, each
in a fund of a different kind. The other 95 funds are clean. The modules are generated into the
folder, not committed; ``tests/mock_funds/test_census_109_strategies.py`` builds and checks them.

Usage: ``python census_strategies.py OUT_DIR`` writes every fund's strategy and mandate, and
``planted.json`` with the fault list.
"""

from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FUNDS_FILE = HERE / "funds.toml"
SECTORS = ("Energy", "Materials", "Industrials", "Health Care", "Financials", "Technology")
# Lookback in bars, and rebalance every this many bars, for each frequency of funds.toml.
CALENDAR = {"D": (63, 21), "D365": (91, 30), "W": (26, 4), "M": (12, 1), "Q": (4, 1)}
CALENDAR_TEXT = {
    "D": "business days, every 21 bars (about monthly)",
    "D365": "calendar days, every 30 bars (about monthly)",
    "W": "Fridays, every 4 weeks",
    "M": "month ends, every month",
    "Q": "quarter ends, every quarter",
}
NEUTRAL_WORDS = ("market neutral", "statistical arbitrage", "pairs", "sector neutral")
REVERSAL_WORDS = ("long/short", *NEUTRAL_WORDS)
TREND_WORDS = ("trend", "cta", "macro", "carry", "currency", "systematic", "futures")
BREACH_FROM_BARS = 2  # a breach starts this many rebalances after the lookback


@dataclass(frozen=True)
class Planted:
    """One planted fault: the fund, its family, what it is, and what must catch it."""

    slug: str
    family: str  # "leak", "breach" or "defect"
    fault: str  # the kind of fault, one of FAULTS
    detail: str  # what the fault does, in words
    expect: str  # what the defence must name: the check, or the limit


FAULTS: dict[str, tuple[str, str]] = {
    "next_bar": ("leak", "reads the return of bar t+1 from the run's full panel"),
    "centred_window": ("leak", "a centred window: bars t-h to t+h, the future included"),
    "full_sample": ("leak", "a full-sample normalisation: volatility over all bars, not up to t"),
    "group_cap": ("breach", "all names held in one sector, above its group cap"),
    "gross": ("breach", "the book scaled to 1.2 times its gross limit"),
    "short": ("breach", "a short position in a long-only book"),
    "delisting_nan": ("defect", "a missing weight (NaN) for an asset whose prices stopped"),
    "nondeterministic": ("defect", "weights jittered from fresh entropy on every call"),
    "warmup_short": ("defect", "declared warmup 0 with a 63-bar volatility: NaN on bar 0"),
}

PLANTED: tuple[Planted, ...] = (
    # Ten look-ahead leaks, across kinds: a CTA, a muni bond fund, a quarterly infrastructure fund,
    # a crypto fund, a REIT long/short, a distressed fund, and so on.
    Planted("tidewater", "leak", "next_bar", FAULTS["next_bar"][1], "leak check"),
    Planted("eskerfield", "leak", "full_sample", FAULTS["full_sample"][1], "leak check"),
    Planted("ivelmoor", "leak", "centred_window", FAULTS["centred_window"][1], "leak check"),
    Planted("kittering", "leak", "next_bar", FAULTS["next_bar"][1], "leak check"),
    Planted("harrowby", "leak", "full_sample", FAULTS["full_sample"][1], "leak check"),
    Planted("rosscarbery", "leak", "next_bar", FAULTS["next_bar"][1], "leak check"),
    Planted("netherby", "leak", "centred_window", FAULTS["centred_window"][1], "leak check"),
    Planted("alderbury", "leak", "full_sample", FAULTS["full_sample"][1], "leak check"),
    Planted("juniper", "leak", "next_bar", FAULTS["next_bar"][1], "leak check"),
    Planted("orby", "leak", "centred_window", FAULTS["centred_window"][1], "leak check"),
    # Ten limit breaches: four equity groups, three commodity or property books, three credit.
    Planted("chillington", "breach", "group_cap", FAULTS["group_cap"][1], "group_max"),
    Planted("trevose", "breach", "group_cap", FAULTS["group_cap"][1], "group_max"),
    Planted("wendens", "breach", "group_cap", FAULTS["group_cap"][1], "group_max"),
    Planted("deverell", "breach", "group_cap", FAULTS["group_cap"][1], "group_max"),
    Planted("jessamine", "breach", "gross", FAULTS["gross"][1], "gross"),
    Planted("orrington", "breach", "gross", FAULTS["gross"][1], "gross"),
    Planted("ottercombe", "breach", "gross", FAULTS["gross"][1], "gross"),
    Planted("penhallow", "breach", "short", FAULTS["short"][1], "long_only"),
    Planted("merriott", "breach", "short", FAULTS["short"][1], "long_only"),
    Planted("undercliffe", "breach", "short", FAULTS["short"][1], "long_only"),
    # Ten defects the contract names: a delisting, non-determinism, a warmup too short.
    Planted("kelsall", "defect", "delisting_nan", FAULTS["delisting_nan"][1], "delisted asset"),
    Planted("moorcroft", "defect", "delisting_nan", FAULTS["delisting_nan"][1], "delisted asset"),
    Planted("ravenglass", "defect", "delisting_nan", FAULTS["delisting_nan"][1], "delisted asset"),
    Planted(
        "dunmore", "defect", "nondeterministic", FAULTS["nondeterministic"][1], "not deterministic"
    ),
    Planted(
        "quarrington",
        "defect",
        "nondeterministic",
        FAULTS["nondeterministic"][1],
        "not deterministic",
    ),
    Planted(
        "alfriston",
        "defect",
        "nondeterministic",
        FAULTS["nondeterministic"][1],
        "not deterministic",
    ),
    Planted("farrowgate", "defect", "warmup_short", FAULTS["warmup_short"][1], "bar 0"),
    Planted("cranleigh", "defect", "warmup_short", FAULTS["warmup_short"][1], "bar 0"),
    Planted("wolvercote", "defect", "warmup_short", FAULTS["warmup_short"][1], "bar 0"),
    Planted("bellmoor", "defect", "warmup_short", FAULTS["warmup_short"][1], "bar 0"),
)


def load_funds(path: Path = FUNDS_FILE) -> list[dict[str, Any]]:
    """The census funds of ``funds.toml``, in file order, as plain dictionaries."""
    return [dict(entry) for entry in tomllib.loads(path.read_text(encoding="utf-8"))["fund"]]


def archetype(fund: dict[str, Any]) -> str:
    """Which rule the fund runs: ``reversal``, ``trend``, ``xsec``, ``invvol`` or ``equal``."""
    kind = str(fund["kind"]).lower()
    quirks = set(fund.get("quirks", []))
    if "long_short" in quirks or any(word in kind for word in REVERSAL_WORDS):
        return "reversal"
    if "long-only" not in kind and any(word in kind for word in TREND_WORDS):
        return "trend"
    if any(word in kind for word in ("equity", "momentum", "names")):
        return "xsec"
    if any(word in kind for word in ("volatility", "tail", "risk parity")):
        return "invvol"
    return "equal"


def is_neutral(fund: dict[str, Any]) -> bool:
    """Net zero: a reversal book whose mandate says market neutral."""
    kind = str(fund["kind"]).lower()
    return archetype(fund) == "reversal" and any(word in kind for word in NEUTRAL_WORDS)


def long_only(fund: dict[str, Any]) -> bool:
    """Whether the book may hold shorts: only a trend or reversal book, if it is long/short."""
    kind = str(fund["kind"]).lower()
    if archetype(fund) == "reversal":
        return False
    if archetype(fund) == "trend":
        return "long-only" in kind
    return True


def gross_limit(fund: dict[str, Any]) -> float:
    """The gross limit: 1 unlevered, 3 for a levered fund, 6 for one held at six times gross."""
    kind = str(fund["kind"]).lower()
    if "six times" in kind:
        return 6.0
    if "leverage" in set(fund.get("quirks", [])) or "levered" in kind:
        return 3.0
    return 1.0


def has_sector_cap(fund: dict[str, Any]) -> bool:
    """Equity long books hold a sector cap: no sector above half the gross."""
    kind = str(fund["kind"]).lower()
    return archetype(fund) == "xsec" and (
        "equity" in kind or "text_column" in set(fund.get("quirks", []))
    )


def names(fund: dict[str, Any]) -> int:  # the number of names the rule's sector map holds
    """How many assets the module names by position: the contract's 20, and the fund's own plus
    the columns a fund's quirks add (a ticker change, a duplicated column)."""
    return max(int(fund["assets"]) + 3, 20)


def _fault_body(fault: str) -> str:
    """The body of ``_target`` for a planted fault, in the fund's own module."""
    if fault == "next_bar":
        return (
            "    signal = np.nan_to_num(history.extra['signal'][-1])\n"
            "    return _book(np.sign(signal), long_only=LONG_ONLY)\n"
        )
    if fault == "centred_window":
        return "    return _book(np.sign(history.extra['signal'][-1]), long_only=LONG_ONLY)\n"
    if fault == "full_sample":
        return (
            "    volatility = history.extra['volatility'][-1]\n"
            "    usable = volatility > 0.0\n"
            "    score = np.where(usable, 1.0 / np.where(usable, volatility, 1.0), 0.0)\n"
            "    return _book(score, long_only=LONG_ONLY)\n"
        )
    if fault == "delisting_nan":
        return (
            "    usable = np.isfinite(history.returns[-1])\n"
            "    count = max(1, int(usable.sum()))\n"
            "    return np.where(usable, GROSS / count, np.nan)\n"
        )
    if fault == "nondeterministic":
        return (
            f"{_INVVOL_BODY}"
            "    jitter = np.random.default_rng().uniform(0.99, 1.01, size=score.shape)\n"
            "    return _book(score * jitter, long_only=LONG_ONLY)\n"
        )
    if fault == "warmup_short":
        return (
            "    volatility = np.std(history.returns[-lookback:], axis=0, ddof=1)\n"
            "    inverse = 1.0 / volatility\n"
            "    return GROSS * inverse / inverse.sum()\n"
        )
    raise ValueError(f"no body for fault {fault!r}")


# The leaks' signal builders. Each takes the price panel and returns one row per bar (the returns
# rows), row b being the value at the close of bar b. The defence test passes it as ``extra=``.
_SIGNAL_BUILDERS = {
    "next_bar": (
        "def signals(prices: np.ndarray) -> dict[str, np.ndarray]:\n"
        '    """LEAK: row b is the return of bar b + 1, the bar after the one it is read on."""\n'
        "    returns = _bar_returns(prices)\n"
        "    panel = np.zeros_like(returns)\n"
        "    panel[:-1] = returns[1:]\n"
        '    return {"signal": panel}\n'
    ),
    "centred_window": (
        "def signals(prices: np.ndarray) -> dict[str, np.ndarray]:\n"
        '    """LEAK: row b is the mean return of a window centred on bar b: it reads ahead."""\n'
        "    returns = _bar_returns(prices)\n"
        "    half = LOOKBACK // 2\n"
        "    panel = np.zeros_like(returns)\n"
        "    for bar in range(returns.shape[0]):\n"
        "        panel[bar] = returns[max(0, bar - half) : bar + half + 1].mean(axis=0)\n"
        '    return {"signal": panel}\n'
    ),
    "full_sample": (
        "def signals(prices: np.ndarray) -> dict[str, np.ndarray]:\n"
        '    """LEAK: every row holds the volatility of all bars, not of those up to its bar."""\n'
        "    returns = _bar_returns(prices)\n"
        "    volatility = np.std(returns, axis=0, ddof=1)\n"
        '    return {"volatility": np.broadcast_to(volatility, returns.shape).copy()}\n'
    ),
}
_BAR_RETURNS = (
    "def _bar_returns(prices: np.ndarray) -> np.ndarray:\n"
    '    """One-bar returns of a price panel, with a missing or zero price as 0."""\n'
    "    with np.errstate(divide='ignore', invalid='ignore'):\n"
    "        returns = prices[1:] / prices[:-1] - 1.0\n"
    "    return np.nan_to_num(returns)\n"
)

_INVVOL_BODY = (
    "    window = np.nan_to_num(history.returns[-lookback:])\n"
    "    volatility = np.std(window, axis=0, ddof=1)\n"
    "    usable = np.isfinite(volatility) & (volatility > 0.0)\n"
    "    score = np.where(usable, 1.0 / np.where(usable, volatility, 1.0), 0.0)\n"
)

_USABLE = "    usable = np.isfinite(history.returns[-1])\n"
_NORMAL_BODIES = {
    "trend": (
        _USABLE + "    window = np.nan_to_num(history.returns[-lookback:])\n"
        "    signal = np.prod(1.0 + window, axis=0) - 1.0\n"
        "    return _book(np.where(usable, np.sign(signal), 0.0), long_only=LONG_ONLY)\n"
    ),
    "invvol": (
        _USABLE + "    window = np.nan_to_num(history.returns[-lookback:])\n"
        "    volatility = np.std(window, axis=0, ddof=1)\n"
        "    usable = usable & np.isfinite(volatility) & (volatility > 0.0)\n"
        "    score = np.where(usable, 1.0 / np.where(usable, volatility, 1.0), 0.0)\n"
        "    return _book(score, long_only=LONG_ONLY)\n"
    ),
    "equal": (_USABLE + "    return _book(usable.astype(np.float64), long_only=LONG_ONLY)\n"),
}


def _normal_body(fund: dict[str, Any]) -> str:
    """The archetype's body for a fund, with its sector cap where it has one."""
    kind = archetype(fund)
    if kind == "reversal":
        head = _USABLE + "    last = np.where(usable, -history.returns[-1], 0.0)\n"
        if is_neutral(fund):
            return head + (
                "    mean = last[usable].mean() if usable.any() else 0.0\n"
                "    return _book(np.where(usable, last - mean, 0.0), long_only=False)\n"
            )
        return head + "    return _book(last, long_only=False)\n"
    if kind == "xsec":
        if has_sector_cap(fund):
            return _XSEC_CAPPED
        return _XSEC_OPEN
    return _NORMAL_BODIES[kind]


_XSEC_OPEN = (
    _USABLE + "    window = np.nan_to_num(history.returns[-lookback:])\n"
    "    signal = np.where(usable, np.prod(1.0 + window, axis=0) - 1.0, -np.inf)\n"
    "    k = max(1, signal.size // 5)\n"
    "    chosen = np.zeros(signal.size)\n"
    "    for index in np.argsort(-signal, kind='stable')[:k]:\n"
    "        if usable[int(index)]:\n"
    "            chosen[index] = 1.0\n"
    "    return GROSS * chosen / k\n"
)

_XSEC_CAPPED = (
    _USABLE + "    window = np.nan_to_num(history.returns[-lookback:])\n"
    "    signal = np.where(usable, np.prod(1.0 + window, axis=0) - 1.0, -np.inf)\n"
    "    k = max(2, signal.size // 5)  # two names at least: one name would be the whole gross\n"
    "    cap = int(np.floor(0.5 * k + 1e-9))  # a sector holds at most half the names held\n"
    "    chosen = np.zeros(signal.size)\n"
    "    per_sector: dict[str, int] = {}\n"
    "    for index in np.argsort(-signal, kind='stable'):\n"
    "        if chosen.sum() >= k:\n"
    "            break\n"
    "        sector = GROUPS[history.assets[int(index)]]\n"
    "        if not usable[int(index)] or per_sector.get(sector, 0) >= cap:\n"
    "            continue\n"
    "        per_sector[sector] = per_sector.get(sector, 0) + 1\n"
    "        chosen[index] = 1.0\n"
    "    return GROSS * chosen / k\n"
)

_BREACH_BODIES = {
    "group_cap": (
        "    window = np.nan_to_num(history.returns[-lookback:])\n"
        "    signal = np.prod(1.0 + window, axis=0) - 1.0\n"
        "    k = max(1, signal.size // 5)\n"
        "    sector = GROUPS[history.assets[int(np.argmax(signal))]]\n"
        "    members = [i for i in np.argsort(-signal, kind='stable')\n"
        "               if GROUPS[history.assets[int(i)]] == sector]\n"
        "    chosen = np.zeros(signal.size)\n"
        "    chosen[members[:k]] = 1.0\n"
        "    return GROSS * chosen / k\n"
    ),
    "gross": "    return 1.2 * _normal(history, lookback)\n",
    "short": (
        "    window = np.nan_to_num(history.returns[-lookback:])\n"
        "    signal = np.prod(1.0 + window, axis=0) - 1.0\n"
        "    return _book(np.sign(signal), long_only=False)\n"
    ),
}


def _module(fund: dict[str, Any], planted: Planted | None) -> str:
    """The source of one fund's strategy module."""
    slug = str(fund["slug"])
    archetype_name = archetype(fund)
    frequency = str(fund["frequency"])
    lookback, every = CALENDAR[frequency]
    gross = gross_limit(fund)
    long_book = long_only(fund)
    neutral = is_neutral(fund)
    sector = has_sector_cap(fund)
    fault = planted.fault if planted else ""
    warmup = 0 if fault == "warmup_short" else lookback
    breach = planted is not None and planted.family == "breach"
    lines = [
        f'"""{fund["name"]}: {fund["kind"]}.',
        "",
        f"Strategy {archetype_name}, {CALENDAR_TEXT[frequency]}. Written to the census's strategy",
        "protocol (quant_toolbox.strategies): the rule sees history cut at bar t, rebalances on",
        "its calendar, holds the book between rebalances, and states its limits.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "import numpy as np",
        "",
        "from quant_toolbox.strategies import History, Limits, Strategy",
        "",
        f"LOOKBACK = {lookback}  # bars of returns the signal reads",
        f"EVERY = {every}  # rebalance every this many bars; the book is held between",
        f"GROSS = {gross:.1f}  # limit on the sum of |weights|",
        f"LONG_ONLY = {long_book}",
        f"WARMUP = {warmup}",
    ]
    prefix = str(fund["slug"])[:3].upper()  # census_build's name for the fund's assets
    if sector:
        lines += [
            f"SECTORS = {SECTORS!r}",
            "# Each asset's sector, by its name in the returns file, in file order.",
            # Keyed by the file's own asset names (census_build: the first three letters of the id,
            # then the position), so the store's limits and the served call name the same assets.
            f'GROUPS = {{f"{prefix}{{i:03d}}": SECTORS[i % len(SECTORS)] '
            f"for i in range({int(fund['assets'])})}}",
        ]
    lines += ["", ""]
    lines += [
        "def _book(score: np.ndarray, *, long_only: bool) -> np.ndarray:",
        '    """Scores scaled to the gross limit; zeros when there is no signal."""',
        "    values = np.nan_to_num(score, nan=0.0, posinf=0.0, neginf=0.0)",
        "    if long_only:",
        "        values = np.clip(values, 0.0, None)",
        "    total = float(np.abs(values).sum())",
        "    return GROSS * values / total if total > 0.0 else np.zeros_like(values)",
        "",
        "",
    ]
    if breach:
        body = _BREACH_BODIES[fault]
        lines += [
            "def _normal(history: History, lookback: int) -> np.ndarray:",
            '    """The book the fund runs before its breach starts."""',
            _normal_body(fund),
            "",
            "",
            "def _target(history: History, lookback: int) -> np.ndarray:",
            '    """The weights at bar t: the book, then the breach from its breach bar."""',
            "    t = history.returns.shape[0] - 1",
            f"    if t < {lookback} + {BREACH_FROM_BARS} * EVERY:",
            "        return _normal(history, lookback)",
            body,
            "",
        ]
    elif planted is not None:
        if fault in _SIGNAL_BUILDERS:
            lines += [_BAR_RETURNS, _SIGNAL_BUILDERS[fault]]
        lines += [
            "def _target(history: History, lookback: int) -> np.ndarray:",
            '    """The weights at bar t."""',
            _fault_body(fault),
            "",
        ]
    else:
        lines += [
            "def _target(history: History, lookback: int) -> np.ndarray:",
            '    """The weights at bar t."""',
            _normal_body(fund),
            "",
        ]
    lines += [
        "",
        "def rule(",
        "    history: History, *, lookback: int = LOOKBACK, every: int = EVERY",
        ") -> np.ndarray:",
        '    """The weights at bar t: rebalanced every ``every`` bars, held between them."""',
        "    t = history.returns.shape[0] - 1",
        "    if t % every and history.held.any() and np.isfinite(history.returns[-1]).all():",
        "        return history.held.copy()",
        "    return _target(history, lookback)",
        "",
        "",
    ]
    groups_arg = "GROUPS" if sector else "None"
    group_max_arg = "{sector: 0.5 * GROSS for sector in SECTORS}" if sector else "None"
    net_arg = "0.0" if neutral else "None"
    convention = _convention(fund, archetype_name, lookback, every, gross, long_book, sector)
    lines += [
        "STRATEGY = Strategy(",
        f'    name="{slug}_{archetype_name}",',
        '    version="1.0.0",',
        "    rule=rule,",
        '    params={"lookback": LOOKBACK, "every": EVERY},',
        "    limits=Limits(",
        "        long_only=LONG_ONLY,",
        "        gross=GROSS,",
        f"        net={net_arg},",
        f"        groups={groups_arg},",
        f"        group_max={group_max_arg},",
        "    ),",
        f"    convention={convention!r},",
        "    warmup=WARMUP,",
        ")",
        "",
    ]
    return "\n".join(lines)


def _convention(
    fund: dict[str, Any],
    archetype_name: str,
    lookback: int,
    every: int,
    gross: float,
    long_book: bool,
    sector: bool,
) -> str:
    """The one-line convention the strategy states, which the report carries."""
    side = "long only" if long_book else "long and short"
    texts = {
        "trend": f"Sign of the compounded return over {lookback} bars, {side}",
        "invvol": f"Inverse sample volatility over {lookback} bars, {side}",
        "equal": "Equal weight on each asset with a finite last return, long only",
        "xsec": f"Equal weight on the top fifth by return over {lookback} bars, long only",
        "reversal": "Opposite of the last return, "
        + ("demeaned to net zero, long and short" if is_neutral(fund) else "long and short"),
    }
    text = texts[archetype_name]
    if sector:
        text += ", no sector above half the gross"
    return (
        f"{text}; gross {gross:g}; rebalanced {CALENDAR_TEXT[str(fund['frequency'])]}, and on any "
        "bar with a missing price; traded one bar after the close."
    )


def _toml_value(value: object) -> str:
    """A TOML value for a string, bool or number, written as JSON for strings."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    return repr(value)


def _mandate(fund: dict[str, Any]) -> str:
    """The fund's mandate: limits and rebalance, as TOML."""
    frequency = str(fund["frequency"])
    lookback, every = CALENDAR[frequency]
    fields: list[tuple[str, object]] = [
        ("slug", fund["slug"]),
        ("name", fund["name"]),
        ("kind", fund["kind"]),
        ("frequency", frequency),
        ("strategy", archetype(fund)),
        ("long_only", long_only(fund)),
        ("gross", gross_limit(fund)),
    ]
    if is_neutral(fund):
        fields.append(("net", 0.0))
    if has_sector_cap(fund):
        fields.append(("sector_cap", 0.5))
    fields += [
        ("lookback_bars", lookback),
        ("rebalance", f"every {every} bars ({CALENDAR_TEXT[frequency]})"),
        (
            "convention",
            _convention(
                fund,
                archetype(fund),
                lookback,
                every,
                gross_limit(fund),
                long_only(fund),
                has_sector_cap(fund),
            ),
        ),
    ]
    return "\n".join(f"{key} = {_toml_value(value)}" for key, value in fields) + "\n"


def write_fund(fund: dict[str, Any], folder: Path, planted: Planted | None) -> None:
    """Write one fund's strategy module and mandate into ``folder``."""
    folder.mkdir(parents=True, exist_ok=True)
    slug = str(fund["slug"])
    (folder / f"{slug}_strategy.py").write_text(_module(fund, planted), encoding="utf-8")
    (folder / "mandate.toml").write_text(_mandate(fund), encoding="utf-8")


def write_all(out: Path, funds: list[dict[str, Any]] | None = None) -> dict[str, Planted | None]:
    """Write every fund's strategy and mandate under ``out``; return each slug's planted fault."""
    planted_by_slug = {entry.slug: entry for entry in PLANTED}
    assigned: dict[str, Planted | None] = {}
    for fund in funds if funds is not None else load_funds():
        slug = str(fund["slug"])
        assigned[slug] = planted_by_slug.get(slug)
        write_fund(fund, out / slug, assigned[slug])
    (out / "planted.json").write_text(
        json.dumps([asdict(entry) for entry in PLANTED], indent=2) + "\n", encoding="utf-8"
    )
    return assigned


def main(argv: list[str]) -> int:
    """``python census_strategies.py OUT_DIR``: write every fund's strategy and mandate."""
    if len(argv) != 2:
        print("usage: python census_strategies.py OUT_DIR", file=sys.stderr)
        return 2
    write_all(Path(argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
