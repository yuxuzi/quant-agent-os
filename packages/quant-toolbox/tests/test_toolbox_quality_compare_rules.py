"""`[compare]` in `qf.Rules`: saved and read back as TOML like the other keys, its options applied
to `qf.compare`, refused when they cannot be used, and refused by `run`, which does not apply
them; and `Comparison.to_notice`, whose key changes only when the problems do.

The tests that need pandas skip without it, as the other frame tests do.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quant_toolbox.notify import Severity
from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def planted(pd: object) -> tuple[object, object]:
    """Two wide frames over five business days: A differs by 0.5 on the 7th, and B is the same
    series on the right as A, named differently, with no difference."""
    index = pd.bdate_range("2026-01-05", periods=5)  # type: ignore[attr-defined]
    left = pd.DataFrame(  # type: ignore[attr-defined]
        {"A": [1.0, 2.0, 3.0, 4.0, 5.0], "B": [1.0, 1.0, 1.0, 1.0, 1.0]}, index=index
    )
    right = pd.DataFrame(  # type: ignore[attr-defined]
        {"A": [1.0, 2.0, 3.5, 4.0, 5.0], "B": [1.0, 1.0, 1.0, 1.0, 1.0]}, index=index
    )
    return left, right


def test_compare_options_round_trip_through_toml(tmp_path: Path) -> None:
    rules = (
        qf.Rules()
        .compare(atol={"A": 0.001, "B": 0}, rtol=1e-4, dates="period", ids={"A_US": "A"})
        .compare(atol=0.01)  # an option set again replaces the earlier value
    )
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    text = path.read_text(encoding="utf-8")
    assert "[compare]" in text
    back = qf.Rules.from_toml(path)
    assert back == rules
    assert back.compare_options() == {
        "atol": 0.01,
        "rtol": 1e-4,
        "dates": "period",
        "ids": {"A_US": "A"},
    }


def test_a_hand_written_compare_table_reads_back(tmp_path: Path) -> None:
    path = tmp_path / "rules.toml"
    path.write_text(
        'kind = "returns"\n\n[compare]\natol = { A = 0.001 }\nids = { A_US = "A" }\n',
        encoding="utf-8",
    )
    rules = qf.Rules.from_toml(path)
    assert rules.compare_options() == {"atol": {"A": 0.001}, "ids": {"A_US": "A"}}


def test_an_ids_function_is_named_in_the_file_and_given_at_run_time(tmp_path: Path) -> None:
    def strip(name: str) -> str:
        return name.removesuffix(" US")

    rules = qf.Rules().compare(ids="strip_us")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert 'ids = "strip_us"' in path.read_text(encoding="utf-8")
    back = qf.Rules.from_toml(path)
    assert back == rules
    assert back.compare_options(functions={"strip_us": strip})["ids"] is strip
    with pytest.raises(QualityError, match="strip_us"):
        back.compare_options()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"tolerance": 1}, "has no option 'tolerance'"),
        ({"atol": -1.0}, "atol must be"),
        ({"rtol": float("nan")}, "rtol must be"),
        ({"atol": True}, "atol must be"),
        ({"atol": {}}, "empty mapping"),
        ({"dates": "week"}, "dates must be one of"),
        ({"ids": {}}, "empty mapping"),
        ({"ids": {"A": 1}}, "maps names to names"),
        ({"ids": str.upper}, "given at run time"),
    ],
)
def test_a_compare_option_that_cannot_be_used_is_refused(
    options: dict[str, object], message: str
) -> None:
    with pytest.raises(QualityError, match=message):
        qf.Rules().compare(**options)  # type: ignore[arg-type]


def test_run_refuses_rules_with_compare_rather_than_drop_them() -> None:
    pd = pandas()
    frame = pd.DataFrame({"A": [0.1, 0.2, 0.3]}, index=pd.bdate_range("2026-01-05", periods=3))  # type: ignore[attr-defined]
    rules = qf.Rules().check("outliers").compare(atol=0.01)
    with pytest.raises(QualityError, match=r"\[compare\].*compare_options"):
        qf.run(frame, rules)


def test_compare_options_drive_qf_compare() -> None:
    pd = pandas()
    left, right = planted(pd)
    strict = qf.compare(left, right)
    assert int((strict.kinds.to_numpy() == "differ").sum()) == 1
    relaxed = qf.compare(left, right, **qf.Rules().compare(atol=0.6).compare_options())
    assert int((relaxed.kinds.to_numpy() == "differ").sum()) == 0


def test_to_notice_is_info_when_the_frames_agree_and_warns_otherwise() -> None:
    pd = pandas()
    left, right = planted(pd)
    agreed = qf.compare(left, left)
    notice = agreed.to_notice(name="vendors", source="nightly")
    assert notice.severity is Severity.INFO
    assert notice.key == "compare:vendors:agrees"

    found = qf.compare(left, right)
    notice = found.to_notice(name="vendors", source="nightly", link="https://example.test/run")
    assert notice.severity is Severity.WARNING
    assert notice.source == "nightly" and notice.link == "https://example.test/run"
    assert notice.facts[0][0] == "breaks in A"
    assert notice.key.startswith("compare:vendors:") and notice.key != "compare:vendors:agrees"


def test_to_notice_key_changes_with_the_problems_not_their_size() -> None:
    pd = pandas()
    left, right = planted(pd)
    first = qf.compare(left, right).to_notice(name="vendors")
    worse = right.copy()
    worse.loc[worse.index[0], "A"] = 9.0  # more breaking cells in the same column
    again = qf.compare(left, worse).to_notice(name="vendors")
    assert first.key == again.key
    other = right.copy()
    other["B"] = other["B"] + 1.0  # a new column breaks
    changed = qf.compare(left, other).to_notice(name="vendors")
    assert changed.key != first.key


def test_settings_stay_last_in_the_rules_and_round_trip_in_any_order(tmp_path: Path) -> None:
    rules = qf.Rules().compare(atol=0.01).check("outliers").check("missing_values")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules
    assert [step.id for step in rules.check_steps] == ["outliers", "missing_values", "compare"]
    assert "[checks.compare]" not in path.read_text(encoding="utf-8")


def test_compare_is_reserved_as_a_check_name() -> None:
    with pytest.raises(QualityError, match="reserved"):
        qf.Rules().check("compare")
