"""Check the census against its expected outcomes: fail on any unclassified outcome.

``expected.toml`` says, per fund and call, what the platform must do: serve and match the known
answer, or be refused, or differ from it for a documented reason (see the file's header). This runs
the census for the given seeds, compares every observation with that manifest, and exits non-zero
on an unclassified outcome: an error or a difference the manifest does not list, an expected
refusal that now succeeds, an expected difference that vanished, or a listed defect.

    uv run python examples/mock-funds/census/census_eval.py                       # default seed
    uv run python examples/mock-funds/census/census_eval.py --seeds 20261225-20261249
    uv run python examples/mock-funds/census/census_eval.py --scenarios all   # 20 scenarios too

``--scenarios`` also runs the named scenarios of ``census_scenarios.py`` (or ``all``) at every
fund, judged by ``scenarios.toml``: a market scenario by this manifest against the changed market's
known answers, a delivery scenario against the same seed's run without it. ``--funds`` limits a
run to some funds, for a quick check.

The summary comes first, by disposition and habit, then the first mismatch for each fund with its
local context. ``--out`` (default under the system temporary folder, never the repository) writes a
JSON run manifest: seeds, fund slugs, git commit, package versions, input file hashes, and the
verdict of every call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from dataclasses import asdict, dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import census_build  # noqa: E402
import census_run  # noqa: E402
from census_run import Observation  # noqa: E402
from census_scenarios import SCENARIOS  # noqa: E402

MANIFEST = HERE / "expected.toml"
SCENARIO_MANIFEST = HERE / "scenarios.toml"
SAME_TOLERANCE = 1e-12  # relative: a delivery scenario's figure against the run without it
WARNED_WEIGHT = re.compile(r"weight of (-?[\d.]+)%")
WEIGHT_TOLERANCE = 1e-4  # absolute: a warned weight is printed to two places, in percent
PACKAGES = ("quant-agent-os", "quant-toolbox", "numpy", "pandas")


@dataclass
class Verdict:
    """One call's, or one figure's, outcome against the manifest."""

    seed: int
    fund: str
    call: str
    figure: str  # empty for the call as a whole
    verdict: str  # exact | classified | unclassified | defect
    disposition: str = ""
    habit: str = ""
    detail: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    scenario: str = ""  # empty for the run without a scenario


def load_manifest(path: Path = MANIFEST) -> dict[str, Any]:
    """Read and check the expected-outcome manifest."""
    manifest: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1:
        raise ValueError(f"{path}: schema {manifest.get('schema')!r} is not supported; expected 1")
    return manifest


def load_scenarios(path: Path = SCENARIO_MANIFEST) -> dict[str, dict[str, Any]]:
    """Read and check the scenarios' expected outcomes, by scenario name."""
    document = tomllib.loads(path.read_text(encoding="utf-8"))
    if document.get("schema") != 1:
        raise ValueError(f"{path}: schema {document.get('schema')!r} is not supported; expected 1")
    entries = {item["name"]: item for item in document["scenario"]}
    if set(entries) != set(SCENARIOS):
        raise ValueError(f"{path} must list every scenario of census_scenarios.py once")
    for name, item in entries.items():
        if item["expect"] != {"market": "judged", "delivery": item["expect"]}[SCENARIOS[name].kind]:
            raise ValueError(f"{path}: {name} expects {item['expect']!r}, not its kind's")
        if item["expect"] not in ("judged", "invariant", "refused"):
            raise ValueError(f"{path}: {name}: unknown expectation {item['expect']!r}")
    return entries


def with_scenario(
    manifest: dict[str, Any], entry: dict[str, Any], slugs: list[str]
) -> dict[str, Any]:
    """The manifest a market scenario is judged by: its outcomes merged into the base's.

    An outcome for fund ``"*"`` applies at every fund. Where the base has an outcome for the same
    call, the two merge: a refusal by either is expected (with either's text), each lists its
    differences (the scenario's replace the base's for the same figure), and either's
    ``seed_sensitive`` holds.
    """
    outcomes = {(item["fund"], item["call"]): item for item in manifest.get("outcome", [])}
    for item in entry.get("outcome", []):
        for slug in slugs if item["fund"] == "*" else [item["fund"]]:
            outcomes[(slug, item["call"])] = _merge(outcomes.get((slug, item["call"])), item, slug)
    return {**manifest, "outcome": list(outcomes.values())}


def _merge(base: dict[str, Any] | None, scenario: dict[str, Any], slug: str) -> dict[str, Any]:
    if base is None:
        return {**scenario, "fund": slug}
    refusals = [item for item in (scenario, base) if item["status"] == "refused"]
    merged = {**(refusals[0] if refusals else base), "fund": slug}
    if refusals:
        merged["status"] = "refused"
        merged["error_contains"] = [text for item in refusals for text in _texts(item)]
    listed = [*base.get("difference", []), *scenario.get("difference", [])]
    figures = {difference["figure"]: difference for difference in listed}
    merged["difference"] = list(figures.values())
    merged["seed_sensitive"] = bool(base.get("seed_sensitive") or scenario.get("seed_sensitive"))
    return merged


def _texts(entry: dict[str, Any]) -> list[str]:
    """An outcome's ``error_contains``: one text or a list of them."""
    found = entry.get("error_contains", "")
    return [found] if isinstance(found, str) else list(found)


def _index(manifest: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(item["fund"], item["call"]): item for item in manifest.get("outcome", [])}


def _defects(manifest: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {
        (item["fund"], item["call"], item.get("figure", "")): item
        for item in manifest.get("defect", [])
    }


def _warned_weight(observation: Observation) -> float:
    return sum(
        float(found) / 100 for text in observation.warnings for found in WARNED_WEIGHT.findall(text)
    )


def evaluate_fund(
    seed: int,
    observations: list[Observation],
    known: dict[str, Any],
    manifest: dict[str, Any],
    *,
    scenario: str = "",
    bounds: bool = True,
) -> list[Verdict]:
    """Compare one fund's observations with the manifest; one verdict per call or figure.

    ``bounds`` false ignores each difference's ``max_relative``: a market scenario changes the size
    of a habit's effect, not its cause, so the bounds measured without one do not apply.
    """
    outcomes, defects = _index(manifest), _defects(manifest)
    tolerance = float(manifest.get("exact_tolerance", 1e-9))
    verdicts: list[Verdict] = []

    def add(
        item: Observation, figure: str, verdict: str, entry: dict[str, Any] | None, **kw: Any
    ) -> None:
        bad = defects.get((item.fund, item.call, figure))
        if bad is not None and verdict != "exact":
            verdict, entry = "defect", bad
            kw["detail"] = f"listed defect: {bad.get('reproduction', '')}"
        verdicts.append(
            Verdict(
                seed,
                item.fund,
                item.call,
                figure,
                verdict,
                (entry or {}).get("disposition", ""),
                (entry or {}).get("habit", ""),
                kw.get("detail", ""),
                kw.get("context", {}),
                scenario,
            )
        )

    for item in observations:
        entry = outcomes.get((item.fund, item.call))
        context: dict[str, Any] = {"status": item.status, "warnings": item.warnings[:2]}
        if item.status != "ok":
            context["error"] = (item.error or "")[:300]
            if entry is None or entry["status"] != "refused":
                add(item, "", "unclassified", None, detail="unexpected refusal", context=context)
            elif not any(text in (item.error or "") for text in _texts(entry)):
                detail = f"refused for another reason than {entry['error_contains']!r}"
                add(item, "", "unclassified", entry, detail=detail, context=context)
            else:
                add(item, "", "classified", entry, detail="refused as expected")
            continue
        if entry is not None and entry["status"] == "refused" and not entry.get("seed_sensitive"):
            add(
                item,
                "",
                "unclassified",
                entry,
                detail="expected refusal now succeeds",
                context=context,
            )
            continue
        listed = {d["figure"]: d for d in (entry or {}).get("difference", [])}
        errors = census_run.compare(item, known)
        for figure, relative in sorted(errors.items()):
            context = {
                "tool": item.figures.get(figure),
                "relative_error": relative,
                "warnings": item.warnings[:2],
            }
            if relative <= tolerance:
                if figure in listed and not listed[figure].get("seed_sensitive"):
                    detail = "expected difference vanished: update expected.toml"
                    add(
                        item, figure, "unclassified", listed[figure], detail=detail, context=context
                    )
                else:
                    add(item, figure, "exact", None)
            elif figure not in listed:
                add(
                    item,
                    figure,
                    "unclassified",
                    None,
                    detail="unlisted difference",
                    context=context,
                )
            elif (
                listed[figure].get("explained_by") == "warned_weight"
                and abs(relative * float(known["gross_exposure"]) - abs(_warned_weight(item)))
                > WEIGHT_TOLERANCE
            ):
                detail = "the shortfall is not the weight the tool warned it left out"
                add(item, figure, "unclassified", listed[figure], detail=detail, context=context)
            elif bounds and relative > float(listed[figure].get("max_relative", float("inf"))):
                bound = listed[figure]["max_relative"]
                detail = (
                    f"{item.fund} {item.call} {figure}: measured {relative:.4g} "
                    f"exceeds the bound {bound:.4g}"
                )
                add(item, figure, "unclassified", listed[figure], detail=detail, context=context)
            else:
                add(item, figure, "classified", listed[figure])
        if not errors:
            add(item, "", "exact", None)
    return verdicts


def _differences(item: Observation, base: Observation) -> list[str]:
    """How a call's outcome differs from the same call's without a delivery scenario.

    Its status, the kind of its error, its number of warnings, and its figures must be the same.
    A message may quote the cell or date as the file wrote it, so its text may differ.
    """
    found = []
    kind = (item.error or "").partition(":")[0]
    if item.status != base.status or kind != (base.error or "").partition(":")[0]:
        found.append(f"status {base.status} -> {item.status}: {(item.error or '')[:200]}")
    if len(item.warnings) != len(base.warnings):
        found.append(f"warnings {len(base.warnings)} -> {len(item.warnings)}")
    for name in sorted(set(item.figures) | set(base.figures)):
        got, want = item.figures.get(name), base.figures.get(name)
        if isinstance(got, (int, float)) and isinstance(want, (int, float)):
            if abs(got - want) > SAME_TOLERANCE * max(abs(want), 1e-300):
                found.append(f"{name} {want!r} -> {got!r}")
        elif got != want:
            found.append(f"{name} {want!r} -> {got!r}")
    return found


def judge_delivery(
    seed: int,
    scenario: str,
    entry: dict[str, Any],
    observations: list[Observation],
    baseline: list[Observation],
    manifest: dict[str, Any],
) -> list[Verdict]:
    """Judge one fund's calls under a delivery scenario against the same calls without it.

    ``invariant``: every call answers as it does without the scenario. ``refused``: a call is
    refused with one of the scenario's ``error_contains`` texts, or answers as without the scenario
    (a call that reads no file the scenario changed); a call in ``must_refuse`` that succeeds
    without the scenario must be refused. A call the base manifest expects refused may be refused
    for its own reason.
    """
    before = {item.call: item for item in baseline}
    outcomes = _index(manifest)
    verdicts = []
    for item in observations:
        base = before[item.call]
        changes = _differences(item, base)
        expected = outcomes.get((item.fund, item.call), {})
        name, detail, disposition, habit = _delivery_verdict(entry, item, base, changes, expected)
        context = {"status": item.status, "error": (item.error or "")[:300], "changes": changes}
        verdicts.append(
            Verdict(
                seed, item.fund, item.call, "", name, disposition, habit, detail, context, scenario
            )
        )
    return verdicts


def _delivery_verdict(
    entry: dict[str, Any],
    item: Observation,
    base: Observation,
    changes: list[str],
    expected: dict[str, Any],
) -> tuple[str, str, str, str]:
    """One call's verdict, detail, disposition, and habit under a delivery scenario."""
    refuse = entry["expect"] == "refused"
    must = item.call in entry.get("must_refuse", [])
    texts = entry.get("error_contains", [])
    refused = item.status != "ok"
    if refuse and refused and any(text in (item.error or "") for text in texts):
        return "classified", "refused, naming the cause", "refused_by_design", ""
    named = any(text in warning for text in texts for warning in item.warnings)
    if refuse and not refused and item.call == "list_datasets" and named:
        return "classified", "named in the listing", "refused_by_design", ""
    if refuse and must and not changes and base.status == "ok":
        return "unclassified", "must be refused, but answered", "", ""
    if not changes or (refuse and not must and all(c.startswith("warnings") for c in changes)):
        return "exact", "as without the scenario", "", ""
    if (
        refused
        and expected.get("status") == "refused"
        and any(text in (item.error or "") for text in _texts(expected))
    ):
        return (
            "classified",
            "refused for the fund's own habit",
            expected.get("disposition", ""),
            expected.get("habit", ""),
        )
    return "unclassified", f"not as without the scenario: {'; '.join(changes)[:300]}", "", ""


def _digest(folder: Path) -> str:
    sha = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            sha.update(path.name.encode() + hashlib.sha256(path.read_bytes()).digest())
    return sha.hexdigest()


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _commit() -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(HERE), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return done.stdout.strip()


def _versions() -> dict[str, str]:
    found = {}
    for name in PACKAGES:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "not installed"
    return found


def parse_seeds(text: str) -> list[int]:
    """Seeds as ``2026``, ``20261225-20261249``, or a comma list of either."""
    seeds: list[int] = []
    for part in text.split(","):
        low, _, high = part.strip().partition("-")
        seeds.extend(range(int(low), int(high or low) + 1))
    return seeds


def run_seed(
    seed: int,
    manifest: dict[str, Any],
    root: Path,
    scenarios: dict[str, dict[str, Any]] | None = None,
    funds: list[str] | None = None,
) -> tuple[list[Verdict], dict[str, str]]:
    """Build the estate for ``seed`` under ``root``, run every fund, and judge the observations.

    With ``scenarios`` (entries of ``scenarios.toml`` by name), each is then built and run at every
    fund too. ``funds`` limits the run to those slugs.
    """
    specs = [spec for spec in census_build.load_funds() if funds is None or spec.slug in funds]
    slugs = [spec.slug for spec in specs]
    verdicts: list[Verdict] = []
    hashes: dict[str, str] = {}
    baseline: dict[str, list[Observation]] = {}
    for spec in specs:
        census_build.build_fund(spec, root / "base", seed)
        hashes[spec.slug] = _digest(root / "base" / spec.slug)
        known = _known(root / "base", spec.slug)
        baseline[spec.slug] = census_run.run_fund(spec, root / "base")
        verdicts += evaluate_fund(seed, baseline[spec.slug], known, manifest)
    for name, entry in (scenarios or {}).items():
        scenario, folder = SCENARIOS[name], root / name
        judged = with_scenario(manifest, entry, slugs)
        for spec in specs:
            census_build.build_fund(spec, folder, seed, scenario.market)
            if scenario.deliver is not None:
                scenario.deliver(folder / spec.slug)
            hashes[f"{name}/{spec.slug}"] = _digest(folder / spec.slug)
            found = census_run.run_fund(spec, folder)
            if scenario.kind == "market":
                known = _known(folder, spec.slug)
                verdicts += evaluate_fund(seed, found, known, judged, scenario=name, bounds=False)
            else:
                verdicts += judge_delivery(seed, name, entry, found, baseline[spec.slug], manifest)
    return verdicts, hashes


def _known(root: Path, slug: str) -> dict[str, Any]:
    known: dict[str, Any] = json.loads(
        (root / slug / "known_answers.json").read_text(encoding="utf-8")
    )
    return known


def summarize(verdicts: list[Verdict]) -> str:
    """Counts by disposition and habit, then the first mismatch per fund with its context."""
    classified = Counter((v.disposition, v.habit) for v in verdicts if v.verdict == "classified")
    by_verdict = Counter(v.verdict for v in verdicts)
    lines = [
        "Outcomes: " + ", ".join(f"{count} {name}" for name, count in sorted(by_verdict.items())),
    ]
    names = list(dict.fromkeys(v.scenario for v in verdicts if v.scenario))
    if names:
        lines += ["", "By scenario (exact, classified, unclassified or defect):"]
        for name in names:
            found = Counter(v.verdict for v in verdicts if v.scenario == name)
            failed = found["unclassified"] + found["defect"]
            lines.append(f"  {name:20} {found['exact']:6} {found['classified']:6} {failed:6}")
    lines += ["", "By root cause (disposition, habit: count of classified outcomes):"]
    for (disposition, habit), count in sorted(classified.items()):
        lines.append(f"  {disposition:20} {habit:20} {count}")
    bad = [v for v in verdicts if v.verdict in ("unclassified", "defect")]
    if bad:
        lines += ["", f"MISMATCHES: {len(bad)}; the first for each fund:"]
        first: dict[tuple[str, str], Verdict] = {}
        for item in bad:
            first.setdefault((item.scenario, item.fund), item)
        for (scenario, fund), item in first.items():
            figure = f".{item.figure}" if item.figure else ""
            where = f" scenario {scenario}" if scenario else ""
            lines.append(
                f"  [{item.verdict}] seed {item.seed}{where} {fund} {item.call}{figure}: "
                f"{item.detail}"
            )
            lines.append(f"      context: {json.dumps(item.context, default=str)[:600]}")
    return "\n".join(lines)


def write_run_manifest(
    path: Path,
    seeds: list[int],
    verdicts: list[Verdict],
    hashes: dict[int, dict[str, str]],
    scenarios: list[str] | None = None,
    funds: list[str] | None = None,
) -> None:
    """Write the run's provenance and every verdict as JSON."""
    inputs = [MANIFEST, HERE / "funds.toml", HERE / "census_build.py", HERE / "census_run.py"]
    if scenarios:
        inputs += [SCENARIO_MANIFEST, HERE / "census_scenarios.py"]
    document = {
        "seeds": seeds,
        "scenarios": scenarios or [],
        "funds": funds or [spec.slug for spec in census_build.load_funds()],
        "git_commit": _commit(),
        "packages": _versions(),
        "input_hashes": {item.name: _file_hash(item) for item in inputs},
        "fund_folder_hashes": {str(seed): found for seed, found in hashes.items()},
        "verdicts": [asdict(v) for v in verdicts],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1, default=str), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """Run the evaluator; exit 1 when any outcome is unclassified or a defect."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else "")
    parser.add_argument("--seeds", default=str(census_build.DEFAULT_SEED))
    parser.add_argument("--scenarios", default="", help="scenario names, comma separated, or 'all'")
    parser.add_argument("--funds", default="", help="fund slugs, comma separated (default: all)")
    parser.add_argument(
        "--out", type=Path, default=Path(tempfile.gettempdir()) / "census-eval" / "run.json"
    )
    args = parser.parse_args(argv)
    seeds, manifest = parse_seeds(args.seeds), load_manifest()
    names = (
        list(SCENARIOS) if args.scenarios == "all" else [n for n in args.scenarios.split(",") if n]
    )
    unknown = sorted(set(names) - set(SCENARIOS))
    if unknown:
        parser.error(f"unknown scenarios {unknown}; choose from {sorted(SCENARIOS)}")
    entries = load_scenarios() if names else {}
    scenarios = {name: entries[name] for name in names}
    funds = [slug for slug in args.funds.split(",") if slug] or None
    known_slugs = {spec.slug for spec in census_build.load_funds()}
    if funds and set(funds) - known_slugs:
        parser.error(f"unknown funds {sorted(set(funds) - known_slugs)}")
    verdicts: list[Verdict] = []
    hashes: dict[int, dict[str, str]] = {}
    for seed in seeds:
        with tempfile.TemporaryDirectory(prefix="census-eval-") as folder:
            found, hashes[seed] = run_seed(seed, manifest, Path(folder), scenarios, funds)
        verdicts += found
        print(f"seed {seed}: {len(found)} verdicts", file=sys.stderr)
    write_run_manifest(args.out, seeds, verdicts, hashes, names, funds)
    print(summarize(verdicts))
    print(f"\nrun manifest: {args.out}")
    return 1 if any(v.verdict in ("unclassified", "defect") for v in verdicts) else 0


if __name__ == "__main__":
    sys.exit(main())
