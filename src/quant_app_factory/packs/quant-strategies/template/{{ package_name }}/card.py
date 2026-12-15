"""STRATEGIES.md, written from the store: each strategy's name, version, convention, limits,
parameters, and spec hash. The card is generated; edit the strategies, then write it again."""

from __future__ import annotations

from quant_toolbox.strategies import Limits, Strategy

from .store import STORE


def describe_limits(limits: Limits) -> str:
    """The limits as one line of text, in the order a reader checks them."""
    parts = ["long only" if limits.long_only else "long and short"]
    if limits.max_weight is not None:
        parts.append(f"each weight at most {limits.max_weight:g}")
    if limits.gross is not None:
        parts.append(f"gross at most {limits.gross:g}")
    if limits.net is not None:
        parts.append(f"net {limits.net:g}")
    if limits.group_max is not None:
        parts.append("group caps " + ", ".join(f"{g} {c:g}" for g, c in limits.group_max.items()))
    return "; ".join(parts)


def _row(strategy: Strategy) -> str:
    params = ", ".join(f"{key}={value!r}" for key, value in strategy.params.items()) or "none"
    return (
        f"| `{strategy.name}` | {strategy.version} | {strategy.convention} | "
        f"{describe_limits(strategy.limits)} | {params} | `{strategy.spec_hash}` |"
    )


def render_card() -> str:
    """The text of STRATEGIES.md for every strategy in the store."""
    lines = [
        "# Strategies",
        "",
        "Generated from `store.py` by `strategies card`. The figures are the strategies' own",
        "statements of what they do: research, not orders.",
        "",
        "| Name | Version | Convention | Limits | Parameters | Spec hash |",
        "| --- | --- | --- | --- | --- | --- |",
        *(_row(strategy) for strategy in STORE),
        "",
    ]
    return "\n".join(lines)
