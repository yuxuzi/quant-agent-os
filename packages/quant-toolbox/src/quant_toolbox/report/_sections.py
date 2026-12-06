"""Choosing a built-in report's sections by name: the tear sheet, the factsheet, and the risk
report share this check, so an unknown name is refused the same way in each."""

from __future__ import annotations

from collections.abc import Iterable


def chosen_sections(
    sections: Iterable[str] | None,
    *,
    default: tuple[str, ...],
    valid: tuple[str, ...],
    report: str,
) -> tuple[str, ...]:
    """The section names to build, in the order given. ``None`` is ``default``, which is every
    section the report has, in its order. A name that is not in ``valid`` is refused, and the
    message lists the valid names; so is a name given twice."""
    if sections is None:
        return default
    if isinstance(sections, str):
        raise ValueError(f"sections is a list of section names, not the string {sections!r}.")
    names = tuple(sections)
    unknown = [name for name in names if name not in valid]
    if unknown:
        raise ValueError(
            f"Unknown {report} section(s) {', '.join(map(repr, unknown))}; "
            f"use one or more of {', '.join(valid)}."
        )
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"Give each {report} section once; repeated: {', '.join(repeated)}.")
    return names
