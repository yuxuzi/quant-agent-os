# 0039: Tool versions follow the release

- Status: accepted, on the owner's decision of 2026-12-02; amends [decision 0015](0015-metering-quotas-and-entitlements.md),
  section 3, for served tools, [decision 0035](0035-what-1.0-promises.md)'s "Served tools" row, and
  [decision 0027](0027-quant-toolbox-package.md)'s release of the toolbox
- Date: 2026-12-02

## Context

Since 0015, each served tool has carried its own semantic version: `analyze_risk` 3.0.0, `research_report` 3.0.1,
`describe_template` 1.0.1. A client reads those numbers beside the platform's version in `qaos://server/info`, and
they tell it nothing about which release it runs. A tool's number also moves on its own schedule, so a platform
release can look like it went backwards for some tools and forwards for others. Under the per-tool rule,
`run_backtest` would have become 1.1.0 in a 1.0.x release, which reads as a new platform minor.

The lock already checks what matters: each tool's schemas and permissions, and whether a change is breaking.

## Decision

**Served tools carry the platform's version.** Each `@tool` declares `version=__version__`, so every served tool is at the
release's version. A release sets them all together; there is no per-tool number to bump.

**The lock still records schemas.** `scripts/tool-versions.lock` keeps each tool's permissions and both schemas, and the
platform tests check the release against it:

- every served tool is at the release version;
- a schema or permission change needs a lock update, whatever its size;
- a **major** change (breaking, as [0015](0015-metering-quotas-and-entitlements.md) defines it) is refused unless the release's
  major is greater than the locked major. It ships as a new tool beside the old one (the deprecation rule of 0015 and
  [0035](0035-what-1.0-promises.md)), or in a major release;
- a version-only difference asks for a lock update and blocks nothing.

**Additive changes may ship in any release**, as an optional input, a new output field, or a new enum value. A minor or
patch release may add tools, as Quant Toolbox's patches may add names (0035).

**Firms' own tools keep per-tool semver.** A firm's tools are checked by `quant_agent_os.testing` against the firm's own lock,
without a release (decision 0024), so each keeps its own `MAJOR.MINOR.PATCH`.

This supersedes section 3, rule 1 of decision 0015 for served tools. Its rules on deprecation, the changelog, and the lock
otherwise stand.

## Exceptions

- **2026-12-06, 1.0.4: context fields on `DatasetInfo`.** 1.0.4 adds optional currency, frequency, source
  date, and vintage/as-of fields to `quant_agent_os.data.DatasetInfo`, and so to `list_datasets`'s output,
  each defaulting to `None`. That changes a pinned public signature in a patch release, which
  [0035](0035-what-1.0-promises.md) does not allow, with the owner's approval. Existing calls and outputs are
  unchanged. The pull request that implements it updates the public API lock and adds a changelog entry
  naming this exception. No other surface changes in 1.0.4 without the owner's approval.

## Consequences

- **A one-time reset in 1.0.2.** Eight served tools go down, and three go up, with no schema change in any of them:

  | Tool | Was | Now |
  | --- | --- | --- |
  | `analyze_performance` | 2.1.0 | 1.0.2 |
  | `analyze_risk` | 3.0.0 | 1.0.2 |
  | `analyze_signal` | 2.0.0 | 1.0.2 |
  | `check_spec` | 2.0.0 | 1.0.2 |
  | `find_related_signals` | 1.2.0 | 1.0.2 |
  | `get_source_passage` | 1.1.0 | 1.0.2 |
  | `list_datasets` | 2.0.0 | 1.0.2 |
  | `research_report` | 3.0.1 | 1.0.2 |
  | `describe_template` | 1.0.1 | 1.0.2 |
  | `run_backtest` | 1.0.0 | 1.0.2 |
  | `server_info` | 1.0.0 | 1.0.2 |

  The reset is recorded in [the tools changelog](../tools-changelog.md). It is the only time the numbers move down.
- **Provenance stays readable.** A run record keeps the version it was written with, so a run from 1.0.0 still names
  `analyze_risk` 3.0.0.
- **Quant Toolbox follows the same release** from 1.0.2 (0035), so a generated application and the platform name one version.
- **The lock check gains a mode.** `check_lock(..., release=)` is the release mode; without `release` it is unchanged and is
  what a firm's own lock uses.
