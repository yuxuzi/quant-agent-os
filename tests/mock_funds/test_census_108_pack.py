"""Census round 1.0.8, group P: the quant-data pack's data-quality profile, with its compare
component, on the 35 vendor pairs, adopted as a user adopts them from the README and config.toml.

The project is rendered once, offline, from this checkout (as tests/factory/test_quant_data.py
does). Each pair gets its own folder: two sources in config.toml, ingest, promote, then the
project's own `compare` and `run` commands. Scores come from the `--json` and `--html` the pack
writes, checked against qf.compare called directly with the same settings and the same dedupe.
Tests that record a finding pass on today's behavior and say so in their names.
"""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder
from quant_toolbox.quality import frame as qf

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
PLAN = census_build.vendor_plan()

REPO = Path(__file__).resolve().parents[2]
PAIRS = list(PLAN)  # the 35 vendor pairs, in file order
RESTATED = [slug for slug in PAIRS if "restated_date" in PLAN[slug]]
NOT_RESTATED = [slug for slug in PAIRS if "restated_date" not in PLAN[slug]]
WITH_ZEROS = [slug for slug in PAIRS if "zeros_for_blanks" in PLAN[slug]]
PERCENT_AND_LAG = [slug for slug in PAIRS if {"percent_units", "one_day_lag"} <= set(PLAN[slug])]
WORKERS = 8
PREVIEW = 20  # the page shows this many break rows


@dataclass
class Out:
    """One command: its exit code, the first line of its output, and all of its output."""

    code: int
    first: str
    text: str


@dataclass
class Adopted:
    """One pair as the user adopted it: each command's result, and the config they wrote."""

    slug: str
    planted: tuple[str, ...]
    answers: dict[str, Any]
    duplicated: bool
    folder: Path
    ids: dict[str, str] = field(default_factory=dict)
    dates: str = "exact"
    steps: dict[str, Out] = field(default_factory=dict)


def _render(out: Path) -> Path:
    """The quant-data project, rendered from this checkout (the default @v1.0.7 lacks compare)."""
    spec = AppSpec.model_validate(
        {
            "name": "acme-dq",
            "template": "quant-data",
            "profile": "data-quality",
            "description": "Acme data quality",
            "output_dir": str(out),
            "quant_agent_os_source": str(REPO),
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


def _tool(project: Path, cwd: Path, *args: str) -> Out:
    """`acme-dq ARGS`, run in the project's environment as tests/factory/test_quant_data.py does."""
    done = subprocess.run(
        [sys.executable, "-m", "acme_dq.cli", *args],
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": str(project)},
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    text = done.stdout + done.stderr
    lines = text.strip().splitlines()
    return Out(done.returncode, lines[0] if lines else "", text)


def _read(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def _write(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)


def _keep_last(rows: list[list[str]]) -> list[list[str]]:
    """One row per (date, id): the last posting, which is the restatement."""
    last: dict[tuple[str, str], list[str]] = {}
    for row in rows[1:]:
        last[(row[0], row[1])] = row
    return [rows[0], *last.values()]


def _rename(vendor_id: str) -> str:
    """The fund's own id for a vendor id: the rule each pair's rename follows."""
    if vendor_id.endswith(" US Equity"):
        return vendor_id[: -len(" US Equity")]
    return vendor_id[1:]


def _config(
    slug: str, ids: dict[str, str] | None = None, dates: str | None = None, normalize: bool = True
) -> str:
    """The config a user writes for one pair, from the sample in config.toml."""
    lines = [
        "[project]",
        'data = "data"',
        'reports = "reports"',
        "",
        "[[source]]",
        'name = "ours"',
        f'inbox = "inbox/{slug}_returns.csv"',
        'shape = "wide"',
        'kind = "returns"',
        "",
        "[[source]]",
        'name = "vendor"',
        f'inbox = "inbox/{slug}_vendor_returns.csv"',
        'shape = "long"',
        'date = "date"',
        'id = "id"',
        'value = "value"',
        'kind = "returns"',
        "",
        "[[compare]]",
        'left = "ours"',
        'right = "vendor"',
    ]
    if ids:
        pairs = ", ".join(f'"{old}" = "{new}"' for old, new in ids.items())
        lines.append(f"ids = {{ {pairs} }}")
    if dates is not None:
        lines.append(f'dates = "{dates}"')
    lines.append(f"normalize = {'true' if normalize else 'false'}")  # the sample pair: true
    return "\n".join(lines) + "\n"


def _answers(census_root: Path, slug: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((census_root / slug / "known_answers.json").read_text())
    pair: dict[str, Any] = loaded["vendor_pair"]
    return pair


def _adopt(project: Path, census_root: Path, slug: str, folder: Path) -> Adopted:
    """Adopt one pair the way the README and config.toml describe, one command at a time."""
    inbox = folder / "inbox"
    inbox.mkdir(parents=True)
    source = census_root / slug
    shutil.copy(source / f"{slug}_returns.csv", inbox)
    shutil.copy(source / f"{slug}_vendor_returns.csv", inbox)
    raw = _read(inbox / f"{slug}_vendor_returns.csv")
    duplicated = len(_keep_last(raw)) != len(raw)
    answers = _answers(census_root, slug)
    adopted = Adopted(slug, tuple(PLAN[slug]), answers, duplicated, folder)
    steps = adopted.steps
    (folder / "config.toml").write_text(_config(slug), "utf-8")
    steps["ingest ours"] = _tool(project, folder, "ingest", "ours")
    steps["ingest vendor"] = _tool(project, folder, "ingest", "vendor")
    steps["compare before promote"] = _tool(project, folder, "compare", "ours", "vendor")
    steps["promote ours"] = _tool(project, folder, "promote", "ours", "0")
    steps["promote vendor"] = _tool(project, folder, "promote", "vendor", "0")
    steps["first compare"] = _tool(
        project, folder, "compare", "ours", "vendor", "--json", "first.json"
    )
    adopted.ids = {vid: _rename(vid) for vid in sorted({row[1] for row in raw[1:]})}
    adopted.dates = "period" if "month_start_dates" in PLAN[slug] else "exact"
    # The plain compare is uncorrected: its config says normalize = false. The run uses the
    # sample pair's setting, normalize = true (1.0.8), written before the run below.
    (folder / "config.toml").write_text(
        _config(slug, adopted.ids, adopted.dates, normalize=False), "utf-8"
    )
    steps["compare"] = _tool(
        project, folder, "compare", "ours", "vendor", "--json", "plain.json", "--html", "plain.html"
    )
    steps["compare --normalize"] = _tool(
        project,
        folder,
        "compare",
        "ours",
        "vendor",
        "--normalize",
        "--json",
        "norm.json",
        "--html",
        "norm.html",
    )
    (folder / "config.toml").write_text(_config(slug, adopted.ids, adopted.dates), "utf-8")
    steps["run"] = _tool(project, folder, "run")
    return adopted


@pytest.fixture(scope="module")
def census_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The 35 vendor pairs' funds, built once under a temporary directory."""
    root = tmp_path_factory.mktemp("census_108_pack")
    for slug in PAIRS:
        census_build.build_fund(FUNDS[slug], root)
    return root


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One rendered quant-data project for the module; no test writes to it."""
    return _render(tmp_path_factory.mktemp("quant-data-108"))


@pytest.fixture(scope="module")
def adopted(
    project: Path, census_root: Path, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, Adopted]:
    """Every pair adopted, eight at a time, each in its own folder."""
    base = tmp_path_factory.mktemp("pairs-108")

    def one(slug: str) -> Adopted:
        return _adopt(project, census_root, slug, base / slug)

    with ThreadPoolExecutor(WORKERS) as pool:
        return {item.slug: item for item in pool.map(one, PAIRS)}


@pytest.fixture(scope="module")
def direct(census_root: Path) -> dict[str, Any]:
    """qf.compare on each pair's two files with the pack's settings, called directly."""
    out: dict[str, Any] = {}
    for slug in PAIRS:
        folder = census_root / slug
        ours = pd.read_csv(folder / f"{slug}_returns.csv", index_col=0)
        ours.index = pd.to_datetime(ours.index)
        ours.index.name = None
        vendor = pd.read_csv(folder / f"{slug}_vendor_returns.csv", parse_dates=["date"])
        # the toolbox's own long-to-wide, keeping the last posting: the restatement is named
        wide = qf.to_wide(vendor, date="date", id="id", value="value", duplicates="last")
        wide.index.name = None
        wide = wide.rename(columns={c: _rename(c) for c in wide.columns})
        dates = "period" if "month_start_dates" in PLAN[slug] else "exact"
        out[slug] = qf.compare(ours, wide, dates=dates, normalize=True)
    return out


def _json(item: Adopted, name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((item.folder / name).read_text("utf-8"))
    return loaded


def _json_run(item: Adopted) -> dict[str, Any]:
    """The nightly `run`'s summary.json of one pair's folder."""
    loaded: dict[str, Any] = json.loads(
        (item.folder / "reports" / "summary.json").read_text("utf-8")
    )
    return loaded


def _page(item: Adopted, name: str) -> tuple[str, list[tuple[str, str, str]]]:
    """The page's break table: its caption, and each row as (date label, column, kind)."""
    text = (item.folder / name).read_text("utf-8")
    section = re.search(r"<h2>(First \d+ of \d+ breaks)</h2>(.*?)</section>", text, re.S)
    if section is None:
        return "", []
    rows = re.findall(
        r'<tr><th scope="row" class="num">([^<]+)</th><td class="num">([^<]+)</td>'
        r'<td class="num">[^<]*</td><td class="num">[^<]*</td><td class="num">([^<]*)</td></tr>',
        section.group(2),
    )
    return section.group(1), [(unescape(d).split(" ")[0], c, k) for d, c, k in rows]


def _is_planted(answers: dict[str, Any], label: str, column: str, monthly: bool) -> bool:
    """A row is a planted break when its column is the planted asset and its date label is the
    firm's date or the vendor's stamp (a lagged break is posted, and so dated, one period later)."""
    for planted in answers["breaks"]:
        if planted["asset"] != column:
            continue
        for day in (planted["date"], planted["vendor_date"]):
            if (label[:7] == day[:7]) if monthly else (label[:10] == day[:10]):
                return True
    return False


def _planted_found(answers: dict[str, Any], rows: list[tuple[str, str]], monthly: bool) -> int:
    """How many of the planted breaks some row matches (each planted break counts once)."""
    return sum(
        any(
            column == planted["asset"]
            and ((label[:7] == day[:7]) if monthly else (label[:10] == day[:10]))
            for label, column in rows
            for day in (planted["date"], planted["vendor_date"])
        )
        for planted in answers["breaks"]
    )


def _mask_rows(comparison: Any) -> list[tuple[str, str]]:
    """Every break cell of a qf comparison, as (date label, column)."""
    mask = comparison.mask
    return [
        (str(day), str(column))
        for day in mask.index
        for column in mask.columns
        if bool(mask.loc[day, column])
    ]


def _monthly(slug: str) -> bool:
    return bool(FUNDS[slug].frequency == "M")


# ---------------------------------------------------------------- the adoption itself


@pytest.mark.parametrize("slug", PAIRS)
def test_every_command_of_every_pair_exits_as_documented_with_no_traceback(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    item = adopted[slug]
    for name, out in item.steps.items():
        assert "Traceback" not in out.text, (name, out.text[-400:])
        assert out.code in (0, 1, 2), (name, out.code)


@pytest.mark.parametrize("slug", PAIRS)
def test_the_compare_before_promote_names_the_promote_command(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    out = adopted[slug].steps["compare before promote"]
    assert out.code == 2
    assert (
        out.first == "Refused: ours has no current version yet; promote one with promote ours N, "
        "or name a --delivery and a --version."
    )


@pytest.mark.parametrize("slug", RESTATED)
def test_restated_vendor_file_is_ingested_and_its_restatement_is_named_holds(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    """Since 1.0.8 a repeated (date, id) is a restatement: the last posting is kept and named."""
    item = adopted[slug]
    assert "pair(s) repeat" not in item.steps["first compare"].text  # no refusal for the repeat
    assert item.steps["compare"].code in (0, 1)
    causes = _json(item, "plain.json")["causes"]
    assert "restatement" in {cause["kind"] for cause in causes}
    run = _json_run(item)
    vendor = next(source for source in run["sources"] if source["source"] == "vendor")
    assert any(f["check"] == "restated" and f["severity"] == "warning" for f in vendor["findings"])


@pytest.mark.parametrize("slug", RESTATED)
def test_restated_pair_compares_without_a_hand_dedupe_holds(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    """The pack keeps the last posting itself: no hand dedupe, and the pair compares cells.
    The counts equal a hand dedupe (keep last) in the same-counts test."""
    plain = _json(adopted[slug], "plain.json")
    assert plain["counts"]["cells"] > 0


@pytest.mark.parametrize("slug", NOT_RESTATED)
def test_no_shared_ids_before_the_rename_exits_by_the_rule_and_says_ids_holds(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    """Since the compare fix round, the headline says what is missing: ids= (round K5: nothing).
    A pair that also has a period match compares nothing too: exit 2 (1.0.8, finding P-5)."""
    item = adopted[slug]
    out = item.steps["first compare"]
    hinted = _json(item, "first.json")["period_hint"]
    assert out.code == (2 if hinted else 0)
    word = "nothing" if hinted else "warnings"
    assert out.first.startswith(f"ours-vendor: {word}; no cells on both sides")
    assert "ids=" in out.text


# ---------------------------------------------------------------- the pack against qf


@pytest.mark.parametrize("slug", PAIRS)
def test_the_pack_gives_the_same_counts_and_causes_as_qf_compare_directly(
    slug: str, adopted: dict[str, Adopted], direct: dict[str, Any]
) -> None:
    norm = _json(adopted[slug], "norm.json")
    comparison = direct[slug]
    assert norm["counts"]["cells"] == int(comparison.kinds.to_numpy().size)
    assert norm["counts"]["breaks"] == int(comparison.mask.to_numpy().sum())
    assert sorted(c["kind"] for c in norm["causes"]) == sorted(c.kind for c in comparison.causes)


@pytest.mark.parametrize("slug", PAIRS)
def test_each_planted_break_is_a_break_in_the_comparison(
    slug: str, census_root: Path, direct: dict[str, Any]
) -> None:
    answers = _answers(census_root, slug)
    assert _planted_found(answers, _mask_rows(direct[slug]), _monthly(slug)) == 5


@pytest.mark.parametrize("slug", PAIRS)
def test_the_page_lists_all_five_planted_breaks_when_there_are_at_most_twenty(
    slug: str, adopted: dict[str, Adopted], census_root: Path
) -> None:
    item = adopted[slug]
    caption, rows = _page(item, "norm.html")
    breaks = _json(item, "norm.json")["counts"]["breaks"]
    if breaks <= PREVIEW:
        assert caption == f"First {breaks} of {breaks} breaks"
        assert _planted_found(item.answers, [(d, c) for d, c, _ in rows], _monthly(slug)) == 5
    else:
        assert caption == f"First {PREVIEW} of {breaks} breaks"


def test_no_planted_break_is_hidden_past_the_first_twenty_rows_holds(
    adopted: dict[str, Adopted],
) -> None:
    """Round K5 hid planted breaks past the page's 20 rows at chillington, tidewater, tollerton,
    and yealmpton, where percent units with a lag broke every cell; now none is hidden."""
    hidden = []
    for slug in PAIRS:
        item = adopted[slug]
        breaks = _json(item, "norm.json")["counts"]["breaks"]
        _, rows = _page(item, "norm.html")
        if (
            breaks > PREVIEW
            and _planted_found(item.answers, [(d, c) for d, c, _ in rows], _monthly(slug)) < 5
        ):
            hidden.append(slug)
    assert hidden == []


@pytest.mark.parametrize("slug", PAIRS)
def test_named_causes_are_the_ones_qf_can_name_when_applied(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    """Each planted scale, lag, zeros, and month-start dating is named and applied. The restated
    date is named and applied too: the last posting is compared (1.0.8, finding P-1)."""
    planted = set(adopted[slug].planted)
    applied = {c["kind"] for c in _json(adopted[slug], "norm.json")["causes"] if c["applied"]}
    kinds = {
        "percent_units": "scale",
        "one_day_lag": "lag",
        "zeros_for_blanks": "zeros",
        "month_start_dates": "dates",
        "restated_date": "restatement",
    }
    assert applied == {kind for cause, kind in kinds.items() if cause in planted}


@pytest.mark.parametrize("slug", [s for s in PERCENT_AND_LAG if s != "yealmpton"])
def test_percent_units_with_a_lag_names_both_and_leaves_the_planted_breaks_holds(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    """Round K5: no cause and over 1,000 breaks; now both causes are applied."""
    norm = _json(adopted[slug], "norm.json")
    assert {"scale", "lag"} <= {c["kind"] for c in norm["causes"] if c["applied"]}
    assert norm["counts"]["breaks"] == 5


@pytest.mark.parametrize("slug", WITH_ZEROS)
def test_zeros_for_blanks_are_named_and_blanked_holds(
    slug: str, adopted: dict[str, Adopted], census_root: Path, direct: dict[str, Any]
) -> None:
    planted_found = _planted_found(
        _answers(census_root, slug), _mask_rows(direct[slug]), _monthly(slug)
    )
    breaks = _json(adopted[slug], "norm.json")["counts"]["breaks"]
    assert planted_found == 5
    assert breaks == planted_found  # round K5: the zeros were breaks too
    assert "zeros" in {
        c["kind"] for c in _json(adopted[slug], "norm.json")["causes"] if c["applied"]
    }


@pytest.mark.parametrize("slug", [s for s in RESTATED if s not in PERCENT_AND_LAG])
def test_a_restated_date_is_not_a_break_and_is_named_as_a_restatement_holds(
    slug: str, adopted: dict[str, Adopted], census_root: Path, direct: dict[str, Any]
) -> None:
    item = adopted[slug]
    restated = _answers(census_root, slug)["restated_date"]["date"]
    rows = _mask_rows(direct[slug])
    monthly = _monthly(slug)
    assert not any(
        (label[:7] == restated[:7]) if monthly else (label[:10] == restated[:10])
        for label, _ in rows
    )
    assert "restatement" in {c["kind"] for c in _json(item, "norm.json")["causes"]}


def test_the_lag_edge_is_left_out_not_counted_as_breaks_holds(
    adopted: dict[str, Adopted],
) -> None:
    """Round K5 counted the lag's last date as a break in each of 60 columns; it is left out."""
    item = adopted["hendon"]
    norm = _json(item, "norm.json")
    _, rows = _page(item, "norm.html")
    assert norm["counts"]["breaks"] == 5
    assert norm["counts"]["columns_with_breaks"] == 5
    assert _json(item, "plain.json")["counts"]["breaks"] == 78240
    assert not any(label == "2026-11-30" for label, _, _ in rows)


def test_a_lagged_break_in_a_flat_column_is_dated_by_our_date_holds(
    adopted: dict[str, Adopted],
) -> None:
    item = adopted["varley"]
    _, rows = _page(item, "norm.html")
    planted = next(b for b in item.answers["breaks"] if b["asset"] == "VAR005")
    assert planted["date"] == "2022-12-05"
    assert ("2022-12-05", "VAR005", "differ") in rows
    assert not any(label == "2022-12-06" and column == "VAR005" for label, column, _ in rows)


MONTHLY = [slug for slug in PAIRS if _monthly(slug)]


@pytest.mark.parametrize("slug", MONTHLY)
def test_a_monthly_pair_with_exact_dates_compares_nothing_and_exits_two_holds(
    slug: str, adopted: dict[str, Adopted], tmp_path: Path, project: Path
) -> None:
    """Since 1.0.8 a pair with no cell on both sides and a period match exits 2 (nothing), and
    names dates = "period" on the terminal and in its JSON."""
    copy = tmp_path / slug
    shutil.copytree(adopted[slug].folder, copy)
    text = (copy / "config.toml").read_text("utf-8")
    (copy / "config.toml").write_text(text.replace('dates = "period"', 'dates = "exact"'), "utf-8")
    out = _tool(project, copy, "compare", "ours", "vendor", "--normalize", "--json", "exact.json")
    summary = json.loads((copy / "exact.json").read_text("utf-8"))
    assert out.code == 2
    assert summary["counts"]["cells"] == 0
    assert summary["structure"]["dates_left_only"] > 0
    assert summary["status"] == "nothing"
    assert summary["period_hint"] is True
    assert 'dates = "period"' in out.text


@pytest.mark.parametrize("slug", MONTHLY)
def test_a_monthly_pair_names_dates_period_on_its_output_and_json_holds(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    first = adopted[slug].steps["first compare"]
    assert "dates='period' matches them" in first.text
    assert _json(adopted[slug], "first.json")["period_hint"] is True
    assert _json(adopted[slug], "plain.json")["period_hint"] is False  # period: cells compare


def test_the_nightly_run_counts_the_normalized_breaks_holds(
    adopted: dict[str, Adopted],
) -> None:
    """Since 1.0.8 the sample pair normalizes, so run counts the breaks left: 5, not 39,150."""
    item = adopted["ulverston"]
    run = _json_run(item)
    assert item.steps["run"].code == 1
    assert run["pairs"][0]["counts"] == _json(item, "norm.json")["counts"]
    assert run["pairs"][0]["counts"]["breaks"] == 5
    assert run["pairs"][0]["normalize"] is True


@pytest.mark.parametrize("slug", PAIRS)
def test_the_run_summary_and_exit_code_reflect_the_pair(
    slug: str, adopted: dict[str, Adopted]
) -> None:
    item = adopted[slug]
    run = _json_run(item)
    assert item.steps["run"].code == run["exit_code"] == 1
    assert run["pairs"][0]["status"] == "errors"
    assert run["pairs"][0]["counts"] == _json(item, "norm.json")["counts"]


def test_the_html_page_names_the_cause_and_lists_the_five_breaks_at_hendon(
    adopted: dict[str, Adopted],
) -> None:
    item = adopted["hendon"]
    text = (item.folder / "norm.html").read_text("utf-8")
    caption, rows = _page(item, "norm.html")
    assert "Causes" in text
    assert "lag" in text.lower()
    assert caption == "First 5 of 5 breaks"
    assert _planted_found(item.answers, [(d, c) for d, c, _ in rows], False) == 5


def test_yealmpton_names_its_lag_and_no_offset_holds(
    adopted: dict[str, Adopted],
) -> None:
    """Round K5 named a false fee offset at yealmpton and missed its lag."""
    causes = _json(adopted["yealmpton"], "norm.json")["causes"]
    assert not any(c["kind"] == "offset" for c in causes)
    assert any(c["kind"] == "lag" and c["applied"] for c in causes)
    assert "one_day_lag" in adopted["yealmpton"].planted


def test_the_readme_teaches_the_compare_command_holds(project: Path) -> None:
    readme = (project / "README.md").read_text("utf-8")
    assert "acme-dq compare" in readme
    assert "[[compare]]" in readme
    assert "## Compare two sources" in readme


def test_the_config_template_names_the_long_source_keys_holds(project: Path) -> None:
    config = (project / "config.toml").read_text("utf-8")
    assert '# shape = "long"' in config
    assert '# date = "date"' in config and '# id = "id"' in config and '# value = "value"' in config


@pytest.mark.parametrize("which", ["unknown", "missing"])
def test_error_paths_are_one_line_refusals_with_exit_two(
    which: str, adopted: dict[str, Adopted], project: Path, tmp_path: Path
) -> None:
    folder = adopted["hendon"].folder
    if which == "unknown":
        out = _tool(project, folder, "compare", "ours", "nope", "--json", "x.json")
        assert out.code == 2
        assert out.first.startswith("Refused: No source 'nope' in config.toml")
    else:
        (tmp_path / "config.toml").write_text(
            _config("hendon").replace("inbox/hendon_vendor_returns.csv", "inbox/none.csv"), "utf-8"
        )
        out = _tool(project, tmp_path, "ingest", "vendor")
        assert out.code == 2
        assert out.first.startswith("Refused: The inbox of vendor")
    assert "Traceback" not in out.text
