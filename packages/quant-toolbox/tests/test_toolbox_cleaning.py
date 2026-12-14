"""quant_toolbox.cleaning: known answers for reading, profiling, planning, fixing, and versions."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import stat
from pathlib import Path

import pytest

from quant_toolbox import cleaning
from quant_toolbox.cleaning import _cells
from quant_toolbox.cleaning.__main__ import main
from quant_toolbox.cleaning._check import plan_json, read_plan

MESSY = """date,price,volume,traded_at,side,note
2024-01-02,101.5,"1,200",2024-01-02 09:30:00,yes,ok
03/01/2024, 102.0 ,1300,2024-01-03T09:30:00Z,no,
2024/01/04,N/A,(50),2024-01-04 09:30,Y,late
2024-01-05,103.2,12%,2024-01-05 09:30:00+01:00,n,
2024-01-05,103.2,12%,2024-01-05 09:30:00+01:00,n,
45296,abc,1400,2024-01-08 09:30:00,yes,
2024-01-09,9999,1500,2024-01-09 09:30:00,no,-
2024-01-07,104.1,1600,2024-01-07 09:30:00,no,
2024-01-10,104.3,1700,2024-01-10 09:30:00,no,
2024-01-11,104.2,1650,2024-01-11 09:30:00,yes,
2024-01-12,104.6,1720,2024-01-12 09:30:00,no,
"""


@pytest.fixture
def messy(tmp_path: Path) -> Path:
    path = tmp_path / "messy.csv"
    path.write_text(MESSY, "utf-8")
    return path


# ---- one cell ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cell", "kind", "canonical"),
    [
        ("1,200", "number", "1200.0"),
        ("(50)", "number", "-50.0"),
        ("12%", "number", "0.12"),
        ("$1,000.5", "number", "1000.5"),
        ("\u22123", "number", "-3.0"),
        ("1300", "number", "1300"),
        (" 102.0 ", "number", "102.0"),
        ("N/A", "number", ""),
        ("abc", "number", None),
        ("03/01/2024", "date", "2024-03-01"),
        ("13/01/2024", "date", "2024-01-13"),
        ("2024/1/4", "date", "2024-01-04"),
        ("20240105", "date", "2024-01-05"),
        ("45296", "date", "2024-01-05"),
        ("5-Jan-2024", "date", "2024-01-05"),
        ("Jan 5, 2024", "date", "2024-01-05"),
        ("2024-02-30", "date", None),
        ("2024-01-03T09:30:00Z", "datetime", "2024-01-03T09:30:00+00:00"),
        ("2024-01-04 09:30", "datetime", "2024-01-04T09:30:00"),
        ("2024-01-05 09:30:00+0100", "datetime", "2024-01-05T09:30:00+01:00"),
        ("9:30 PM", "time", "21:30:00"),
        ("12:05 am", "time", "00:05:00"),
        ("25:00", "time", None),
        ("Y", "boolean", "true"),
        ("no", "boolean", "false"),
        ("  text ", "text", "text"),
    ],
)
def test_a_cell_reads_to_its_canonical_form(cell: str, kind: str, canonical: str | None) -> None:
    assert _cells.normalize_cell(cell, kind) == canonical


def test_choices_change_how_an_ambiguous_cell_reads() -> None:
    assert _cells.normalize_cell("03/01/2024", "date", day_first=True) == "2024-01-03"
    assert _cells.normalize_cell("1,5", "number") is None
    assert _cells.normalize_cell("1,5", "number", comma_decimal=True) == "1.5"
    assert _cells.normalize_cell("12%", "number", percent="points") == "12.0"
    stamp = _cells.normalize_cell("2024-01-04 09:30", "datetime", assume_offset="+00:00")
    assert stamp == "2024-01-04T09:30:00+00:00"


# ---- loading -------------------------------------------------------------------------------------


def test_csv_json_dicts_and_records_load_as_the_same_text(tmp_path: Path) -> None:
    columns = {"date": ["2024-01-02", "2024-01-03"], "x": [1.5, None]}
    records = [{"date": "2024-01-02", "x": 1.5}, {"date": "2024-01-03", "x": None}]
    (tmp_path / "t.csv").write_text("date,x\n2024-01-02,1.5\n2024-01-03,\n", "utf-8")
    (tmp_path / "records.json").write_text(json.dumps(records), "utf-8")
    (tmp_path / "split.json").write_text(
        json.dumps({"columns": ["date", "x"], "data": [["2024-01-02", 1.5], ["2024-01-03", None]]}),
        "utf-8",
    )
    tables = [
        cleaning.load(tmp_path / "t.csv"),
        cleaning.load(tmp_path / "records.json"),
        cleaning.load(tmp_path / "split.json"),
        cleaning.load(columns),
        cleaning.load(records),
    ]
    assert {table.rows for table in tables} == {(("2024-01-02", "1.5"), ("2024-01-03", ""))}
    assert tables[0].lines == (2, 3) and tables[3].lines == (1, 2)


def test_a_csv_row_keeps_the_physical_line_it_starts_on(tmp_path: Path) -> None:
    path = tmp_path / "multiline.csv"
    # newline="" keeps the \n inside the quoted cell on Windows, where text mode writes \r\n.
    path.write_text('a,b\n1,"hello\nworld"\n\n2,x,extra\n3,"y"\n', "utf-8", newline="")
    raw = cleaning.load(path)
    assert raw.lines == (2, 5, 6)  # the quoted cell spans lines 2 and 3; line 4 is blank
    assert raw.notes == ("Line 5 has 3 cells; the header has 2.",)
    fixed, changes = cleaning.fix(raw, [cleaning.Fix("set_missing", "b", lines=[5])])
    assert fixed.column("b") == ["hello\nworld", "", "y"] and changes[0].line == 5


def test_a_ragged_csv_loses_no_cell_and_says_so(tmp_path: Path) -> None:
    path = tmp_path / "ragged.csv"
    path.write_text("a,b\n1,2\n3\n4,5,6\n", "utf-8")
    raw = cleaning.load(path)
    assert raw.columns == ("a", "b", "extra_3")
    assert raw.rows == (("1", "2", ""), ("3", "", ""), ("4", "5", "6"))
    assert [issue.code for issue in cleaning.check(raw).issues].count("ragged_rows") == 2


def test_unreadable_input_is_refused_with_what_to_give(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("a", "utf-8")
    with pytest.raises(cleaning.CleaningError, match=r"give a \.csv or \.json file"):
        cleaning.load(tmp_path / "x.txt")
    with pytest.raises(cleaning.CleaningError, match="same number of values: a has 2, b has 1"):
        cleaning.load({"a": [1, 2], "b": [1]})


def test_a_dataframe_loads_with_its_named_index_and_comes_back_typed() -> None:
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame(
        {"price": [1.5, float("nan")], "flag": [True, False]},
        index=pandas.Index(pandas.to_datetime(["2024-01-02", "2024-01-03"]), name="date"),
    )
    raw = cleaning.load(frame)
    assert raw.columns == ("date", "price", "flag")
    assert raw.rows == (("2024-01-02", "1.5", "true"), ("2024-01-03", "", "false"))
    found = cleaning.check(raw)
    assert found.kinds == {"date": "date", "price": "number", "flag": "boolean"}
    back = cleaning.to_frame(raw, found.kinds)
    assert back["date"].iloc[1] == pandas.Timestamp("2024-01-03")
    assert back["price"].isna().tolist() == [False, True]


# ---- check -------------------------------------------------------------------------------------


def test_the_profile_gives_counts_statistics_and_kinds(messy: Path) -> None:
    found = cleaning.check(messy)
    price = next(column for column in found.columns if column.name == "price")
    numbers = [101.5, 102.0, 103.2, 103.2, 9999.0, 104.1, 104.3, 104.2, 104.6]
    assert (price.kind, price.count, price.missing) == ("number", 11, 1)
    assert price.median == pytest.approx(104.1)
    assert price.mean == pytest.approx(sum(numbers) / len(numbers))
    assert (price.minimum, price.maximum) == (101.5, 9999.0)
    assert price.outliers == [8] and price.unreadable == ["line 7: 'abc'"]
    assert found.kinds == {
        "date": "date",
        "price": "number",
        "volume": "number",
        "traded_at": "datetime",
        "side": "boolean",
        "note": "text",
    }
    date = next(column for column in found.columns if column.name == "date")
    assert (date.minimum, date.maximum) == ("2024-01-02", "2024-03-01")


def test_the_issues_name_each_problem_and_its_lines(messy: Path) -> None:
    found = cleaning.check(messy)
    codes = {(issue.code, issue.column): issue for issue in found.issues}
    assert codes[("ambiguous_dates", "date")].lines == [3]
    assert codes[("repeated_dates", "date")].lines == [5, 6, 7]  # 45296 is 2024-01-05
    assert codes[("unsorted_dates", "date")].severity == "warning"
    assert codes[("unreadable", "price")].lines == [7]
    assert codes[("outliers", "price")].lines == [8]
    assert codes[("formats", "volume")].lines == [2, 4, 5, 6]
    assert codes[("mixed_offsets", "traded_at")].severity == "error"
    assert codes[("duplicate_rows", None)].lines == [6]
    assert "'-'" in codes[("formats", "note")].message
    assert found.counts() == {"error": 4, "warning": 9, "info": 0}


def test_the_plan_turns_on_only_what_loses_nothing(messy: Path) -> None:
    plan = cleaning.check(messy).plan
    steps = {(step.op, step.column, tuple(step.lines)): step for step in plan}
    assert [step.op for step in plan] == sorted((step.op for step in plan), key=cleaning.OPS.index)
    assert steps[("normalize", "date", ())].decision == "day_first"
    assert steps[("normalize", "traded_at", ())].decision == "assume_offset"
    assert steps[("normalize", "volume", ())].enabled
    assert not steps[("set_missing", "price", (7,))].enabled
    assert not steps[("set_missing", "price", (8,))].enabled
    assert not steps[("keep_last", "date", ())].enabled
    assert steps[("drop_duplicates", None, ())].enabled and steps[("sort", "date", ())].enabled


def test_a_clean_table_has_no_issues_and_no_plan() -> None:
    found = cleaning.check({"date": ["2024-01-02", "2024-01-03"], "x": ["1", "2.5"]})
    assert found.issues == [] and found.plan == []


def test_an_edited_plan_round_trips_and_unknown_steps_are_refused(
    messy: Path, tmp_path: Path
) -> None:
    found = cleaning.check(messy)
    path = found.save_plan(tmp_path / "plan.json")
    assert cleaning.load_plan(path) == found.plan
    path.write_text(json.dumps([{"op": "delete_everything"}]), "utf-8")
    with pytest.raises(cleaning.CleaningError, match="Unknown step 'delete_everything'"):
        cleaning.load_plan(path)


def test_a_saved_plan_names_the_table_it_was_made_for(messy: Path, tmp_path: Path) -> None:
    found = cleaning.check(messy)
    saved = json.loads(found.save_plan(tmp_path / "plan.json").read_text("utf-8"))
    assert saved["format"] == 1 and saved["fingerprint"] == found.fingerprint
    assert read_plan(tmp_path / "plan.json") == (found.plan, found.fingerprint)
    (tmp_path / "old.json").write_text(json.dumps(saved["steps"]), "utf-8")  # an older plan
    assert read_plan(tmp_path / "old.json") == (found.plan, "")


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        ({"steps": []}, "is not a plan"),
        ("normalize", "is not a plan"),
        ([["normalize"]], "Step 1 .* is not an object"),
        ([{"op": "normalize", "column": "price", "params": None}], "params must be an object"),
        ([{"op": "normalize", "params": {"kind": "number", "scale": 2}}], "params has 'scale'"),
        ([{"op": "normalize", "params": {"kind": "money"}}], "kind must be one of"),
        ([{"op": "normalize", "params": {"day_first": 1}}], "day_first must be one of"),
        ([{"op": "normalize", "params": {"percent": True}}], "percent must be one of"),
        ([{"op": "set_missing", "lines": [2.5]}], "lines must be a list of line numbers"),
        ([{"op": "set_missing", "lines": "2"}], "lines must be a list of line numbers"),
        ([{"op": "sort", "enabled": "yes"}], "enabled must be true or false"),
        ([{"op": "sort", "decision": "everything"}], "decision must name one of"),
        ([{"op": 7}], "op must be text"),
        ([{"op": "sort", "colour": "red"}], "Step 1 .* unexpected keyword"),
        ([{"column": "price"}], "Step 1 .* missing 1 required"),
    ],
)
def test_a_malformed_plan_is_refused_by_name(plan: object, message: str, tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), "utf-8")
    with pytest.raises(cleaning.CleaningError, match=message):
        cleaning.load_plan(path)


# ---- fix ---------------------------------------------------------------------------------------


def _decided(messy: Path) -> list[cleaning.Fix]:
    plan = cleaning.enable(cleaning.check(messy).plan, "normalize", "date", day_first=True)
    return cleaning.enable(plan, "normalize", "traded_at", assume_offset="+00:00")


def test_fix_refuses_an_open_choice_and_changes_nothing_in_place(messy: Path) -> None:
    raw = cleaning.load(messy)
    with pytest.raises(cleaning.CleaningError, match="needs a choice first: set 'day_first'"):
        cleaning.fix(raw, cleaning.check(raw).plan)
    before = raw.fingerprint()
    cleaning.fix(raw, _decided(messy))
    assert raw.fingerprint() == before


def test_fix_writes_standard_forms_and_logs_every_change(messy: Path) -> None:
    fixed, changes = cleaning.fix(cleaning.load(messy), _decided(messy))
    assert fixed.column("date")[:3] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert fixed.column("volume")[:4] == ["1200.0", "1300", "-50.0", "0.12"]
    assert fixed.column("traded_at")[1] == "2024-01-03T09:30:00+00:00"
    assert "6" not in map(str, fixed.lines)  # the exact repeat on line 6 is dropped
    assert cleaning.Change(3, "date", "03/01/2024", "2024-01-03", "normalize") in changes
    dropped = [change for change in changes if change.op == "drop_duplicates"]
    assert [(change.line, change.column, change.after) for change in dropped] == [(6, None, "")]
    assert fixed.column("price")[fixed.lines.index(7)] == "abc"  # off by default: kept


def test_enabled_lossy_steps_apply_only_to_their_lines(messy: Path) -> None:
    plan = cleaning.enable(_decided(messy), "set_missing", "price")
    fixed, _ = cleaning.fix(cleaning.load(messy), plan)
    price = dict(zip(fixed.lines, fixed.column("price"), strict=True))
    assert price[7] == "" and price[8] == "" and price[2] == "101.5"


# ---- versions ----------------------------------------------------------------------------------


def test_versions_keep_the_original_and_never_overwrite(messy: Path, tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    first = versions.start(messy)
    assert (tmp_path / "work" / "original.csv").read_bytes() == messy.read_bytes()
    if os.name != "nt":
        mode = (tmp_path / "work" / "original.csv").stat().st_mode
        assert not mode & stat.S_IWUSR
    assert versions.start(messy) == first  # starting again is a no-op
    one = versions.commit(_decided(messy), note="formats", author="ops")
    two = versions.commit(cleaning.enable(_decided(messy), "keep_last", "date"), note="dedupe")
    assert [v.number for v in versions.history()] == [0, 1, 2]
    assert (one.parent, two.parent, one.author) == (0, 1, "ops")
    assert versions.read(0).fingerprint() == cleaning.load(messy).fingerprint()
    assert versions.read().fingerprint() == two.fingerprint
    assert versions.changes(1)[0] == cleaning.Change(
        3, "date", "03/01/2024", "2024-01-03", "normalize"
    )
    branch = versions.commit(_decided(messy), note="again from the original", base=0)
    assert branch.parent == 0 and branch.fingerprint == one.fingerprint
    other = tmp_path / "other.csv"
    other.write_text("a\n1\n", "utf-8")
    with pytest.raises(cleaning.CleaningError, match="already keeps another original"):
        versions.start(other)


def test_a_commit_interrupted_before_its_index_is_retried(
    messy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start(messy)

    def stop(self: cleaning.Versions, items: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(cleaning.Versions, "_save_index", stop)
        with pytest.raises(KeyboardInterrupt):
            versions.commit(_decided(messy), note="interrupted")
    assert (tmp_path / "work" / "v1.csv").is_file()
    assert [v.number for v in versions.history()] == [0]

    retried = versions.commit(_decided(messy), note="retried")
    assert [v.number for v in versions.history()] == [0, 1]
    assert retried.note == "retried"
    assert versions.read(1).fingerprint() == retried.fingerprint
    assert not list((tmp_path / "work").glob("*.tmp"))


def test_data_in_memory_is_kept_as_csv(tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    version = versions.start([{"date": dt.date(2024, 1, 2), "x": 1.5}])
    assert version.file == "original.csv" and version.source == "list"
    assert versions.read(0).rows == (("2024-01-02", "1.5"),)


# ---- report and command line -----------------------------------------------------------------


def test_the_report_writes_as_html_and_markdown(messy: Path, tmp_path: Path) -> None:
    from quant_toolbox.report import write_report

    document = cleaning.check(messy).document()
    titles = [block.title for block in document.blocks]
    assert titles == ["Summary", "Fix before use", "Issues", "Columns", "Suggested plan"]
    page = write_report(document, tmp_path / "check.html").read_text("utf-8")
    assert "day first or month first" in page and "Data check" in page
    assert "Suggested plan" in write_report(document, tmp_path / "check.md").read_text("utf-8")


def test_the_command_line_checks_fixes_and_lists(
    messy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = tmp_path / "plan.json"
    assert main(["check", str(messy), "--plan", str(plan), "--report", str(tmp_path / "r.md")]) == 1
    assert main(["fix", str(messy), "--into", str(tmp_path / "work")]) == 2  # choices are open
    edited = cleaning.enable(cleaning.load_plan(plan), "normalize", "date", day_first=True)
    edited = cleaning.enable(edited, "normalize", "traded_at", assume_offset="+00:00")
    found = cleaning.check(messy)
    plan.write_text(plan_json(edited, found.source, found.fingerprint), "utf-8")
    assert main(["fix", str(messy), "--into", str(tmp_path / "work"), "--plan", str(plan)]) == 0
    assert main(["history", str(tmp_path / "work")]) == 0
    out = capsys.readouterr().out
    assert "Version 1:" in out and "v1 from v0" in out


def test_a_commit_while_another_runs_is_refused_not_overwritten(
    messy: Path, tmp_path: Path
) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start(messy)
    lock = tmp_path / "work" / "commit.lock"
    lock.touch()  # another commit holds the lock

    with pytest.raises(cleaning.CleaningError, match=r"Another commit to .* is running"):
        versions.commit(_decided(messy))
    assert [v.number for v in versions.history()] == [0]

    lock.unlink()
    versions.commit(_decided(messy))
    assert [v.number for v in versions.history()] == [0, 1]
    assert not lock.exists()


def _cli_plan(messy: Path, tmp_path: Path) -> Path:
    """A plan for ``messy`` with its open choices made, as an edited check --plan file."""
    plan = tmp_path / "plan.json"
    assert main(["check", str(messy), "--plan", str(plan)]) == 1
    edited = cleaning.enable(cleaning.load_plan(plan), "normalize", "date", day_first=True)
    edited = cleaning.enable(edited, "normalize", "traded_at", assume_offset="+00:00")
    found = cleaning.check(messy)
    plan.write_text(plan_json(edited, found.source, found.fingerprint), "utf-8")
    return plan


def test_the_command_line_refuses_a_plan_made_for_another_table(
    messy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = _cli_plan(messy, tmp_path)
    other = tmp_path / "other.csv"
    other.write_text(messy.read_text("utf-8").replace("9999", "999"), "utf-8")
    work = tmp_path / "work"
    assert main(["fix", str(other), "--into", str(work), "--plan", str(plan)]) == 2
    assert "was made for another table" in capsys.readouterr().err
    assert not work.exists()

    # Once version 1 exists, a plan from the original no longer fits the table it would change.
    assert main(["fix", str(messy), "--into", str(work), "--plan", str(plan)]) == 0
    assert main(["fix", str(messy), "--into", str(work), "--plan", str(plan)]) == 2
    assert f"Run check {work / 'v1.csv'} --plan again" in capsys.readouterr().err
    assert [v.number for v in cleaning.Versions(work).history()] == [0, 1]

    # A version's own plan file is bound to its parent, the original.
    assert read_plan(work / "v1.plan.json")[1] == cleaning.check(messy).fingerprint


def test_the_command_line_refuses_a_plan_that_names_no_table(
    messy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = _cli_plan(messy, tmp_path)
    steps = json.loads(plan.read_text("utf-8"))["steps"]
    plan.write_text(json.dumps(steps), "utf-8")
    assert main(["fix", str(messy), "--into", str(tmp_path / "work"), "--plan", str(plan)]) == 2
    assert "does not name the table it was made for" in capsys.readouterr().err


def test_a_malformed_plan_is_refused_on_the_command_line_without_a_trace(
    messy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = _cli_plan(messy, tmp_path)
    edited = json.loads(plan.read_text("utf-8"))
    edited["steps"][0]["params"] = None
    plan.write_text(json.dumps(edited), "utf-8")
    work = tmp_path / "work"
    assert main(["fix", str(messy), "--into", str(work), "--plan", str(plan)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("Refused: ") and "params must be an object" in err
    assert "Traceback" not in err and not work.exists()


def test_a_refused_first_fix_leaves_no_versions_folder(
    messy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    work = tmp_path / "work"
    assert main(["fix", str(messy), "--into", str(work)]) == 2  # the suggested plan needs choices
    assert "needs a choice first" in capsys.readouterr().err
    assert not work.exists()


# ---- versions recorded from a fix no text plan describes ----------------------------------------


def _recorded_table() -> cleaning.RawTable:
    return cleaning.RawTable(
        ("date", "price"), (("2024-01-02", "1.0"), ("2024-01-03", "")), (2, 3), "made"
    )


def test_a_recorded_version_reads_back_equal_and_lists_its_changes(tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start([{"date": "2024-01-02", "price": 2.0}, {"date": "2024-01-03", "price": 4.0}])
    changes = [cleaning.Change(2, "price", "2.0", "1.0", "scale")]
    table = _recorded_table()

    made = versions.record(table, changes, made_by={"rules": "prices.toml"}, note="halved")

    assert (made.number, made.parent, made.file, made.changes) == (1, 0, "v1.csv", 1)
    assert made.fingerprint == table.fingerprint()
    assert versions.read(1).to_csv() == table.to_csv()
    assert [v.number for v in versions.history()] == [0, 1]
    assert versions.changes(1) == changes
    assert not (tmp_path / "work" / "v1.plan.json").exists()


def test_made_json_holds_what_made_the_version_and_its_parent(tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    original = versions.start([{"date": "2024-01-02", "price": 2.0}])
    versions.record(
        _recorded_table(),
        [],
        made_by={"rules": "prices.toml", "sha256": "ab" * 32, "fixes": ["scale"]},
    )
    made = json.loads((tmp_path / "work" / "v1.made.json").read_text("utf-8"))
    assert made == {
        "made_by": {"rules": "prices.toml", "sha256": "ab" * 32, "fixes": ["scale"]},
        "parent": {
            "source": str(tmp_path / "work" / "original.csv"),
            "fingerprint": original.fingerprint,
        },
    }


def test_a_record_on_an_older_base_and_a_refused_one(tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start([{"date": "2024-01-02", "price": 2.0}])
    versions.commit([], note="nothing changed")
    branch = versions.record(_recorded_table(), [], made_by={"a": 1}, base=0)
    assert branch.parent == 0
    with pytest.raises(cleaning.CleaningError, match="No version 7 in"):
        versions.record(_recorded_table(), [], made_by={"a": 1}, base=7)
    assert [v.number for v in versions.history()] == [0, 1, 2]


def test_a_record_refuses_what_is_not_json_before_writing(tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start([{"date": "2024-01-02", "price": 2.0}])
    with pytest.raises(cleaning.CleaningError, match="made_by must be JSON"):
        versions.record(_recorded_table(), [], made_by={"when": dt.date(2024, 1, 2)})
    with pytest.raises(cleaning.CleaningError, match="made_by must be JSON"):
        versions.record(_recorded_table(), [], made_by={"x": float("nan")})
    assert [v.number for v in versions.history()] == [0]
    assert not (tmp_path / "work" / "v1.csv").exists()


def test_a_record_with_no_versions_or_while_locked_is_refused(tmp_path: Path) -> None:
    with pytest.raises(cleaning.CleaningError, match="keeps no versions yet"):
        cleaning.Versions(tmp_path / "empty").record(_recorded_table(), [], made_by={})
    versions = cleaning.Versions(tmp_path / "work")
    versions.start([{"date": "2024-01-02", "price": 2.0}])
    (tmp_path / "work" / "commit.lock").touch()
    with pytest.raises(cleaning.CleaningError, match=r"Another commit to .* is running"):
        versions.record(_recorded_table(), [], made_by={})
    assert [v.number for v in versions.history()] == [0]


def test_a_commit_after_an_interrupted_record_drops_its_made_json(tmp_path: Path) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start(_messy_rows())
    (tmp_path / "work" / "v1.made.json").write_text("{}", "utf-8")  # an interrupted record
    versions.commit(_decided_for_rows(), note="retried")
    assert not (tmp_path / "work" / "v1.made.json").exists()
    assert (
        read_plan(tmp_path / "work" / "v1.plan.json")[1]
        == cleaning.load(_messy_rows()).fingerprint()
    )


def test_the_command_line_lists_a_recorded_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    versions = cleaning.Versions(tmp_path / "work")
    versions.start([{"date": "2024-01-02", "price": 2.0}])
    versions.record(_recorded_table(), [], made_by={"rules": "r.toml"}, note="by rules")
    assert main(["history", str(tmp_path / "work")]) == 0
    assert "v1 from v0: v1.csv, 0 changes" in capsys.readouterr().out


def _messy_rows() -> list[dict[str, object]]:
    return [{"date": "2024-01-02", "price": "2.0"}, {"date": "2024-01-03", "price": "3.0"}]


def _decided_for_rows() -> list[cleaning.Fix]:
    return cleaning.check(_messy_rows()).plan


def test_a_qf_fix_is_kept_as_a_version_with_known_changes(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    from quant_toolbox.quality import frame as qf

    frame = pd.DataFrame(
        [[1.0, 2.0], [3.0, math.nan], [5.0, 6.0]],
        index=pd.bdate_range("2024-01-01", periods=3).rename("date"),
        columns=["A", "B"],
    )
    versions = cleaning.Versions(tmp_path / "work")
    versions.start(frame)
    fixed = qf.fix(frame, "scale", "flip_sign", allow=("semantic",), factor=2.0)
    table, changes = cleaning.from_fixed(fixed)

    versions.record(table, changes, made_by={"rules": "prices.toml"})

    assert versions.read(1).rows == (
        ("2024-01-01", "-2.0", "-4.0"),
        ("2024-01-02", "-6.0", ""),
        ("2024-01-03", "-10.0", "-12.0"),
    )
    assert versions.read(1).fingerprint() == table.fingerprint()
    listed = [(c.line, c.column, c.before, c.after, c.op) for c in versions.changes(1)]
    assert listed == [
        (2, "A", "1.0", "2.0", "scale"),
        (2, "B", "2.0", "4.0", "scale"),
        (3, "A", "3.0", "6.0", "scale"),
        (4, "A", "5.0", "10.0", "scale"),
        (4, "B", "6.0", "12.0", "scale"),
        (2, "A", "2.0", "-2.0", "flip_sign"),
        (2, "B", "4.0", "-4.0", "flip_sign"),
        (3, "A", "6.0", "-6.0", "flip_sign"),
        (4, "A", "10.0", "-10.0", "flip_sign"),
        (4, "B", "12.0", "-12.0", "flip_sign"),
    ]


def test_a_row_a_fix_drops_has_line_zero_in_the_changes(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    from quant_toolbox.quality import frame as qf

    frame = pd.DataFrame(
        [[1.0], [2.0], [3.0]],
        index=pd.DatetimeIndex(["2024-01-01", "2024-01-01", "2024-01-02"], name="date"),
        columns=["A"],
    )
    fixed = qf.fix(frame, "keep_last_repeat")
    table, changes = cleaning.from_fixed(fixed)
    assert table.rows == (("2024-01-01", "2.0"), ("2024-01-02", "3.0"))
    assert changes == [cleaning.Change(0, "A", "1.0", "", "keep_last_repeat")]


def test_a_fixed_frame_that_repeats_a_date_is_refused_by_name(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    from quant_toolbox.quality import frame as qf

    frame = pd.DataFrame(
        [[1.0], [2.0]],
        index=pd.DatetimeIndex(["2024-01-01", "2024-01-01"], name="date"),
        columns=["A"],
    )
    with pytest.raises(cleaning.CleaningError, match="repeats dates"):
        cleaning.from_fixed(qf.fix(frame, "sort_dates"))
