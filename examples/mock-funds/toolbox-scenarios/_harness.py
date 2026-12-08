"""What every scenario returns, and the two checks they all make.

A scenario is a module ``sNN_<slug>.py`` with ``run(out: Path) -> Outcome``. It builds its own data
with numpy (seeded), uses Quant Toolbox as a quant at that desk would, and checks its figures
against answers computed with numpy alone (``close``) and its refusals of bad input (``refuses``).
A finding is something a quant would trip over, with the evidence that shows it.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Check:
    """One comparison: what the toolbox gave, what was expected, and whether they agree."""

    name: str
    ok: bool
    got: str
    want: str


@dataclass
class Outcome:
    """A scenario's checks, its findings, and the files it wrote."""

    checks: list[Check] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)

    def close(
        self, name: str, got: float, want: float, rel: float = 1e-10, abs_: float = 1e-12
    ) -> None:
        """Check that a toolbox figure equals a numpy-only answer to a relative tolerance."""
        ok = math.isclose(float(got), float(want), rel_tol=rel, abs_tol=abs_)
        self.checks.append(Check(name, ok, repr(float(got)), repr(float(want))))

    def true(self, name: str, condition: bool, detail: str = "") -> None:
        """Check a condition, such as a file existing or a warning naming an asset."""
        self.checks.append(Check(name, bool(condition), detail or str(bool(condition)), "True"))

    def refuses(
        self,
        name: str,
        call: Callable[[], object],
        errors: tuple[type[BaseException], ...] = (ValueError,),
        mentions: str = "",
    ) -> None:
        """Check that bad input is refused with one of ``errors``, naming ``mentions``."""
        try:
            result = call()
        except errors as exc:
            ok = mentions.lower() in str(exc).lower()
            self.checks.append(
                Check(
                    name, ok, f"{type(exc).__name__}: {exc}"[:200], f"refused, naming {mentions!r}"
                )
            )
        except Exception as exc:
            self.checks.append(
                Check(
                    name,
                    False,
                    f"{type(exc).__name__}: {exc}"[:200],
                    f"one of {[e.__name__ for e in errors]}",
                )
            )
        else:
            self.checks.append(Check(name, False, f"returned {result!r}"[:200], "a refusal"))

    def finding(self, text: str) -> None:
        """Record what a quant would trip over, with its evidence (a figure, a message, a size)."""
        self.findings.append(text)
