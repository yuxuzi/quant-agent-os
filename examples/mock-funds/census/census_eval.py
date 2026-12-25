"""Check the census against its expected outcomes: fail on any unclassified outcome.

``expected.toml`` says, per fund and call, what the platform must do: serve and match the known
answer, or be refused, or differ from it for a documented reason (see the file's header). This runs
the census for the given seeds, compares every observation with that manifest, and exits non-zero
on an unclassified outcome: an error or a difference the manifest does not list, an expected
refusal that now succeeds, an expected difference that vanished, or a listed defect.

    uv run python examples/mock-funds/census/census_eval.py                       # default seed
    uv run python examples/mock-funds/census/census_eval.py --seeds 20261225-20261249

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

MANIFEST = HERE / "expected.toml"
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


def load_manifest(path: Path = MANIFEST) -> dict[str, Any]:
    """Read and check the expected-outcome manifest."""
    manifest: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1:
        raise ValueError(f"{path}: schema {manifest.get('schema')!r} is not supported; expected 1")
    return manifest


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
) -> list[Verdict]:
    """Compare one fund's observations with the manifest; one verdict per call or figure."""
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
            )
        )

    for item in observations:
        entry = outcomes.get((item.fund, item.call))
        context: dict[str, Any] = {"status": item.status, "warnings": item.warnings[:2]}
        if item.status != "ok":
            context["error"] = (item.error or "")[:300]
            if entry is None or entry["status"] != "refused":
                add(item, "", "unclassified", None, detail="unexpected refusal", context=context)
            elif entry.get("error_contains", "") not in (item.error or ""):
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
            elif relative > float(listed[figure].get("max_relative", float("inf"))):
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
    seed: int, manifest: dict[str, Any], root: Path
) -> tuple[list[Verdict], dict[str, str]]:
    """Build the estate for ``seed`` under ``root``, run every fund, and judge the observations."""
    census_build.build(root, seed)
    verdicts: list[Verdict] = []
    hashes: dict[str, str] = {}
    for spec in census_build.load_funds():
        hashes[spec.slug] = _digest(root / spec.slug)
        known = json.loads((root / spec.slug / "known_answers.json").read_text(encoding="utf-8"))
        verdicts += evaluate_fund(seed, census_run.run_fund(spec, root), known, manifest)
    return verdicts, hashes


def summarize(verdicts: list[Verdict]) -> str:
    """Counts by disposition and habit, then the first mismatch per fund with its context."""
    classified = Counter((v.disposition, v.habit) for v in verdicts if v.verdict == "classified")
    by_verdict = Counter(v.verdict for v in verdicts)
    lines = [
        "Outcomes: " + ", ".join(f"{count} {name}" for name, count in sorted(by_verdict.items())),
        "",
        "By root cause (disposition, habit: count of classified outcomes):",
    ]
    for (disposition, habit), count in sorted(classified.items()):
        lines.append(f"  {disposition:20} {habit:20} {count}")
    bad = [v for v in verdicts if v.verdict in ("unclassified", "defect")]
    if bad:
        lines += ["", f"MISMATCHES: {len(bad)}; the first for each fund:"]
        first: dict[str, Verdict] = {}
        for item in bad:
            first.setdefault(item.fund, item)
        for fund, item in first.items():
            figure = f".{item.figure}" if item.figure else ""
            lines.append(
                f"  [{item.verdict}] seed {item.seed} {fund} {item.call}{figure}: {item.detail}"
            )
            lines.append(f"      context: {json.dumps(item.context, default=str)[:600]}")
    return "\n".join(lines)


def write_run_manifest(
    path: Path, seeds: list[int], verdicts: list[Verdict], hashes: dict[int, dict[str, str]]
) -> None:
    """Write the run's provenance and every verdict as JSON."""
    inputs = [MANIFEST, HERE / "funds.toml", HERE / "census_build.py", HERE / "census_run.py"]
    document = {
        "seeds": seeds,
        "funds": [spec.slug for spec in census_build.load_funds()],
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
    parser.add_argument(
        "--out", type=Path, default=Path(tempfile.gettempdir()) / "census-eval" / "run.json"
    )
    args = parser.parse_args(argv)
    seeds, manifest = parse_seeds(args.seeds), load_manifest()
    verdicts: list[Verdict] = []
    hashes: dict[int, dict[str, str]] = {}
    for seed in seeds:
        with tempfile.TemporaryDirectory(prefix="census-eval-") as folder:
            found, hashes[seed] = run_seed(seed, manifest, Path(folder))
        verdicts += found
        print(f"seed {seed}: {len(found)} verdicts", file=sys.stderr)
    write_run_manifest(args.out, seeds, verdicts, hashes)
    print(summarize(verdicts))
    print(f"\nrun manifest: {args.out}")
    return 1 if any(v.verdict in ("unclassified", "defect") for v in verdicts) else 0


if __name__ == "__main__":
    sys.exit(main())
