# From your data to a first result

Your own returns file, one computed result, and a report you can keep, with no AI client and no
model. It takes a few minutes; the [rehearsal](plans/release-1.0.4.md#c6-rehearsal-2026-12-08) took under a minute
once the packages were downloaded.

## 1. Install and add the file

```bash
uv tool install --python 3.13 "quant-agent-os[analytics,server,factory] @ git+https://github.com/yuxuzi/quant-agent-os@v1.3.2"
qaos init
qaos data add returns.csv --units decimal          # the id is the file's name: returns
qaos data list
```

`returns.csv` has a date column first and one column per series, returns as fractions (0.012 for
1.2%); `--units decimal` declares that (a file in percent takes `--units percent`), since the platform
never guesses units. `qaos data add` says the frequency its dates show, or refuses the file with what
to fix. [The input contract](input-contract.md) lists every rule a file must meet.

## 2. Compute a result

Save this as `first_result.py`. It asks for the fund's performance against its benchmark, by
reference, as an AI client would:

```python
from quant_agent_os.reporting import render_markdown
from quant_agent_os.runtime import ToolCall
from quant_platform import open_platform

series = {"dataset": "returns", "column": "fund"}
benchmark = {"dataset": "returns", "column": "benchmark"}
with open_platform() as platform:
    result = platform.call("analyze_performance", returns=series, benchmark=benchmark).result()
    print(result["metrics"]["sharpe_ratio"], result["data_context"])
    call = ToolCall(
        tool="analyze_performance",
        arguments={"returns": series, "benchmark": benchmark, "as_of": "2025-03-31"},
    )
    print(render_markdown(platform.report("Fund against benchmark", [call])))
```

```bash
uv run --no-project --with "quant-agent-os[analytics] @ git+https://github.com/yuxuzi/quant-agent-os@v1.3.2" python first_result.py
```

A warning that there is no knowledge store is expected: the research tools need `qaos ingest`, and
analytics does not.

## 3. Read what came back

- **Metrics with their conventions**: annualised with the periods per year the dates show.
- **`data_context`**: each dataset read, with its frequency and last value. `as_of` is the date the
  results should be current on: a dataset whose last value is more than two of its periods earlier is
  marked stale, with a warning. It does not cut the series; every row is used, including rows after it.
- **The report**: findings as `computed` evidence, warnings, and provenance: the run id, the tool's
  version, the dataset's fingerprint, and its context. `qaos runs` lists the run.

## 4. Check a dataset before you rely on it

`check_dataset` scans a dataset for data problems and drafts quality rules for it, read-only:

```python
from quant_platform import open_platform

with open_platform() as platform:
    checked = platform.call("check_dataset", dataset="returns", kind="returns").result()
    print(checked["statement"])
    print(checked["draft"])  # structural fixes only; semantic and lossy fixes are proposals
```

`kind` is `returns`, `prices`, or `weights`. Pass `rules=` with the draft, edited, to try it on a copy:
the result's `dry_run.gate` says whether the fixes did what they claim. To check a dataset a mapping
serves, open the platform on the mapping: `open_platform(datasets=MappedDatasetStore(load_mapping(path)))`,
both from `quant_platform`. Saved rules change what is served only through the mapping's `quality` key
([configuration](configuration.md)).

## Next

- Ask in your AI client: `qaos connect claude --write` ([getting started](getting-started.md)).
- Add documents for cited research: `qaos ingest ~/research`.
- Serve your firm's warehouse instead of files: a `SqlDatasetStore` ([configuration](configuration.md)), or the
  mapping preview, which promises nothing before 1.1 ([the 1.0.4 plan](plans/release-1.0.4.md), W1).
