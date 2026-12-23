# The next release: six gaps the first customer found (design proposals)

Status: owner decisions taken on 2026-12-23. **1.1.2 holds BA-23 and BA-40 only**, built and merged one at a
time (BA-23 first). **No 1.2.0 yet:** BA-59, BA-58, BA-12, and BA-30 stay designed here and are not built until
the owner opens a minor release. For BA-58 the owner took the recommendation: a mismatch is an error, not a
warning. 1.1.1 holds only the BA-31 fix. The findings are in
[the Brackwater round](../../examples/mock-funds/brackwater/adoption/README.md).

## The version number

The owner asked for this release to be 1.1.2. [Decision 0035](../decisions/0035-what-1.0-promises.md): "A minor
release only adds; a patch release only fixes", except that Quant Toolbox's version is the platform's "and a patch
may add names" to it. By item:

| Item | What it adds or changes | Fits a patch (1.1.2)? |
| --- | --- | --- |
| BA-23 | a Quant Toolbox name | yes: a patch may add toolbox names |
| BA-40 | corrects an accounting error; changes results with costs | yes as a fix, announced with its measured size |
| BA-59 | two `qaos` commands | no: a new command is an addition, so a minor |
| BA-58 | a `quant_strategies` name and keyword | no: a minor |
| BA-12 | an eighth standard table | no: a minor, and an amendment to decision 0037 |
| BA-30 | `quant_strategies` names | no: a minor |

Decided: **1.1.2 = BA-23 and BA-40** (the owner's first and second priorities that fit a patch), and the other four wait for a minor release the owner has
not opened. Taking all six as 1.1.2 would need decision 0035 amended so a patch may add any
public name, which the owner declined on 2026-12-21. When a minor release opens, BA-59 comes first.

## BA-23: a standard long-format reader (1.1.2, first)

**Problem.** Vendor files are long (one row per date, name, and value); `quant_toolbox.data.load_csv` reads
only wide tables. `quant_toolbox.data.to_wide` pivots long *columns* already in memory, and
`quant_toolbox.data.sql.pivot_long` pivots rows from a query, but no reader goes from a long file to a
`Table`. Brackwater wrote 153 lines in `qh_core.data`; about 60 of them are reading and pivoting (the rest is
its own source precedence, which stays the firm's).

**API.** One function in `quant_toolbox.data`:

```python
def load_long(
    path: Path,
    *,
    date: str = "date",
    names: str = "entity",
    value: str = "value",
    where: Mapping[str, object] | None = None,
    date_format: str | None = None,
) -> Table
```

It reads a CSV (or, with `read_workbook`'s arguments, a sheet) and returns `to_wide` of its columns, so the
duplicate rule is `to_wide`'s: two rows for one date and name raise `TableError` naming both rows. `where`
filters before the pivot (`{"source": "vendor_a"}`), which is how one long file gives one table per field or
source. Missing cells stay NaN; a name absent on a date is NaN, never 0.

**Not included.** Source precedence, corrections by `as_of`, and calendars are a firm's rules; the toolbox's
calendar functions (`align_to_calendar`) apply after reading.

**Compatibility.** New name only; `load_csv` and `to_wide` are unchanged. The toolbox's API lock and changelog
take the new name.

**Tests.** Known answers: a long file to the wide table; `where`; a duplicate refused with both rows named; a
date format; missing values kept as NaN; the same numbers as `to_wide` on the same columns (property test).
Brackwater's loader rewritten on it, with its parity tests unchanged (the measure of success: lines removed).

**Migration.** None required. A firm that wrote its own reader can replace it.

## BA-59: list and revoke API keys (a later minor, first)

**Problem.** `qaos keys` has only `new`. A key's entry in the keys file already has `disabled`, and a running
server reloads the file without a restart (`KeyRing.from_file`), but a firm must edit the file by hand to
revoke, and nothing records who revoked what.

**API.** Two commands and one field:

- `qaos keys list [--keys FILE] [--all]`: one line per key: its id (the first 12 characters of its hash, which
  identify it without revealing it), principal, tenant, scopes, groups, expiry, created, and status (active,
  expired, disabled). Disabled keys are shown only with `--all`. The key itself is never shown or stored.
- `qaos keys revoke ID [--keys FILE] --reason TEXT`: sets `disabled = true` and records `disabled_at` and the
  reason on that entry, writing the file atomically with mode 0600. An id matching no key, or more than one, is
  refused and nothing changes. A running server stops accepting the key at its next request (the file follows).
- `created` (an aware datetime) on new entries, so `list` can say how old a key is. Existing entries have none
  and list as "created: unknown".

**Audit.** Each `new` and `revoke` appends a line to an audit log beside the keys file
(`api-keys.audit.jsonl`: time, action, key id, principal, operator from the OS user, reason), so a revocation
can be shown afterwards. Revocation is not deletion: the entry stays, disabled, so the audit line keeps meaning.

**Compatibility.** The keys file gains optional fields (`created`, `disabled_at`, `disabled_reason`). The
keys models set no `extra` policy, so pydantic ignores fields it does not know, and an older binary reads a
newer file (a test holds this). Server behaviour is unchanged: it already ignores disabled keys.

**Tests.** `list` shows no key material and marks each status; `revoke` disables exactly one key, a running
`KeyRing` refuses it at once, an ambiguous or unknown id changes nothing, the file stays 0600 and is replaced
atomically, the audit log gets one line per action; an older keys file (no `created`) lists cleanly.

**Migration.** None. Firms that edited the file by hand can switch to `revoke`.

## BA-40: fees reduce the drifted book (1.1.2, second)

**Problem.** `run_backtest` drifts the book between trades by the gross return
(`drifted = held * (1 + r) / (1 + gross)`), but the book's value grows by the net return, after turnover and
holding costs. So the drifted weights are slightly too small after a costly bar, and the next trade is sized
on them. Brackwater measured it: with fees, NAVs differ from its legacy engine by up to 9e-6 over two years;
with fees at zero, they agree to 4e-15. The legacy engine is right: weights are fractions of the book's value
after its costs.

**Change.** Divide by `1 + net` (gross plus cash, less turnover and holding costs). One line in the backtest,
which `walk_forward` uses, so `History.drifted` follows.

**Compatibility.** This changes results: every backtest with a non-zero cost, slightly, from the second trade
on. It is a correction, not an option: two conventions for one quantity would be worse. It goes in the
changelog's "Changed" section and the "For firms" section with the measured size on a known case, and served
tools' outputs change by the same amount (decision 0039: tool versions follow the release). No result with zero
costs changes.

**Tests.** A hand-computed two-bar case with a turnover and a holding cost (the drifted weight equals the
legacy formula); a zero-cost backtest bit-for-bit unchanged; the property that the drifted weights times the
book's value equal the positions' values after costs. Brackwater's ten strict expected failures become passes,
which is the release's acceptance check.

**Migration.** A firm with stored backtests sees small differences when it reruns them; the changelog gives
the size to expect.

## BA-58: refuse a strategy run with settings it is not registered with (a later minor)

**Problem.** A `Strategy`'s identity is its spec hash (name, version, parameters). A firm can run
`dataclasses.replace(strategy, params=...)` through `walk_forward`, and the store will serve the registered
strategy, so served and simulated targets differ with no signal. Brackwater's simulation did exactly that; a
Claude session found it, no test did.

**API.** On `quant_strategies.Store`:

```python
def check(self, strategy: Strategy) -> None
```

It raises `UnregisteredStrategyError` when the store holds a strategy of that name whose spec hash differs, and
names the differing parameters or version. And `walk_forward(..., store=None)`: when a store is given, it calls
`check` first, so a firm that walks strategies itself opts into the check with one argument. `Store.run` and the
served tools already use the registered strategy and need no change.

**An error, not a warning** (owner's decision, 2026-12-23): a warning in a batch job is unread, and the mismatch
makes served and simulated results disagree.

**Compatibility.** New names and a new optional keyword; nothing changes unless a store is passed.

**Tests.** A replaced parameter is named; a different version is named; the registered strategy passes; a name
the store does not hold passes (it is not registered, so there is nothing to disagree with); `walk_forward`
without `store` is unchanged.

**Migration.** Firms that walk strategies directly add `store=STORE`.

## BA-12: a standard FX fixings table (a later minor)

**Problem.** [Decision 0037](../decisions/0037-a-standard-data-model-by-mapping.md) fixes seven standard tables;
FX fixings go in `reference` with the currency and fixing time joined into a name (`EUR_PM`), losing the time,
the source, and the vintage.

**Proposal.** An eighth table, `fx`: `date`, `base`, `quote`, `fixing` (a label such as `WMR 16:00 London`),
`fixing_time` (an aware time), `source`, `value` (units of `quote` per `base`), `as_of` (optional, when the value
was published or revised). The mapping and `check_dataset` validate it like the others, and a reader gives one
wide table per fixing. This is a contract decision (an amendment to 0037), so it needs its own decision record
first.

**Compatibility.** Additive. `reference`-held fixings keep working.

**Tests.** Mapping and validation known answers; a revision with a later `as_of` kept as a second vintage, not an
overwrite; the wide reader at one fixing.

## BA-30: builders that receive more than prices (a later minor)

**Problem.** A store's builder receives only the price panel, so a rule that needs cash rates or roll yields
must read the firm's files by row outside the protocol, and the contract's look-ahead check cannot see those
reads (Brackwater: 41 lines, and an unchecked path).

**Proposal.** A typed input, not a framework:

```python
@dataclass(frozen=True)
class BuilderInput:
    prices: FloatArray
    dates: tuple[dt.date, ...] | None
    assets: tuple[str, ...]
    series: Mapping[str, FloatArray]  # named panels aligned to the price rows, e.g. "cash_rate"
```

`Store(..., series=...)` and `walk_forward(..., series=...)` take the extra panels; a builder declared with one
`BuilderInput` parameter receives it, and a builder with the old one-array signature keeps receiving prices
(chosen by the builder's declared type, checked once at registration, not per call). The contract perturbs the
extra series after a cut as it does prices, so a builder that reads a later rate is refused as a look-ahead.

**Compatibility.** Old builders unchanged. New names only.

**Tests.** Old and new builders side by side; a look-ahead through a series refused; the panels' shape checked
against the price rows.

## Order and size

| Release | Item | Size | Changes results |
| --- | --- | --- | --- |
| 1.1.2, first | BA-23 reader | small | no |
| 1.1.2, second | BA-40 drift | small code, large note | yes, with costs |
| a later minor | BA-59 keys | small to medium | no |
| a later minor | BA-58 check | small | no |
| a later minor | BA-12 FX table | medium, needs a decision record | no |
| a later minor | BA-30 builder input | medium | no |

Each lands as its own pull request with its tests, API lock, changelog entry, and Brackwater's code moved onto
it as the check that it closes the finding. 1.1.1 (BA-31) is tagged before the first 1.1.2 change merges, so
main's "Unreleased" section never mixes the two releases.
