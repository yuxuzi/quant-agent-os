"""brackwater_msp: Brackwater's legacy multi-asset simulation model (fictional, untyped, as found).

Configuration + calendars + market/FX data -> aligned prices -> returns and covariance -> strategy
targets and sleeve backtests -> a nested total -> attribution -> a trading worksheet. A pipeline of
named tasks passes each result to later tasks by name.
"""

import csv
import datetime as dt
import tomllib
from pathlib import Path

import numpy as np

from .attribution import carino_linked, expected_carry, risk_contributions
from .covariance import blended
from .engine import nest, run_sleeve
from .pipeline import Pipeline
from .returns import overlapping_returns, weekly_returns
from .strategies import TARGETS


def _read(path):
    with path.open() as handle:
        return list(csv.DictReader(handle))


def _load(ctx):
    root = ctx["root"]
    cfg = tomllib.loads((root / "config" / "portfolios.toml").read_text())
    inst = _read(root / "data" / "instruments.csv")
    ids = [row["instrument"] for row in inst]
    rows = _read(root / "data" / "prices.csv")
    fx_rows = _read(root / "data" / "fx.csv")
    rate_rows = _read(root / "data" / "cash_rates.csv")
    dates = sorted({r["date"] for r in fx_rows})
    at = {d: i for i, d in enumerate(dates)}
    px = np.full((len(dates), len(ids)), np.nan)
    col = {k: j for j, k in enumerate(ids)}
    for r in rows:
        px[at[r["date"]], col[r["instrument"]]] = float(r["value"])
    for t in range(1, len(dates)):  # fill rule: carry the last close forward
        gap = np.isnan(px[t])
        px[t, gap] = px[t - 1, gap]
    ccys = sorted({r["currency"] for r in fx_rows})
    fx = {c: np.zeros(len(dates)) for c in ccys}
    for r in fx_rows:
        fx[r["currency"]][at[r["date"]]] = float(r["usd_per_unit"])
    fx["USD"] = np.ones(len(dates))
    rates = {}
    for r in rate_rows:
        rates.setdefault(r["currency"], np.zeros(len(dates)))[at[r["date"]]] = float(r["rate"])
    return {
        "cfg": cfg,
        "ids": ids,
        "dates": [dt.date.fromisoformat(d) for d in dates],
        "px": px,
        "ccy": [row["currency"] for row in inst],
        "cls": [row["asset_class"] for row in inst],
        "funded": np.array([row["funded"] == "1" for row in inst]),
        "fx": fx,
        "rates": rates,
    }


def _returns(ctx):
    d = ctx["data"]
    local = d["px"][1:] / d["px"][:-1] - 1.0
    fxr = np.column_stack([d["fx"][c][1:] / d["fx"][c][:-1] - 1.0 for c in d["ccy"]])
    local = np.vstack([np.zeros(local.shape[1]), local])
    fxr = np.vstack([np.zeros(fxr.shape[1]), fxr])
    usd = (1 + local) * (1 + fxr) - 1
    return {"local": local, "fx": fxr, "usd": usd}


def _covariance(ctx):
    d, r = ctx["data"], ctx["returns"]
    cfg = d["cfg"]["covariance"]
    usd_px = np.cumprod(1 + r["usd"], axis=0)
    weekly = weekly_returns(usd_px, d["dates"])
    return {
        "weekly": weekly,
        "overlap5": overlapping_returns(usd_px, 5),
        "blend": blended(r["usd"], d["dates"], cfg),
    }


def _sleeves(ctx):
    d, r = ctx["data"], ctx["returns"]
    out = {}
    for name, spec in d["cfg"]["sleeve"].items():
        out[name] = run_sleeve(name, spec, d, r, TARGETS[spec["strategy"]])
    return out


def _total(ctx):
    d = ctx["data"]
    return nest(ctx["sleeves"], d["cfg"]["total"], d["dates"])


def _attribution(ctx):
    d, sleeves, total = ctx["data"], ctx["sleeves"], ctx["total"]
    cov = ctx["covariance"]["blend"]
    look = total["look_through"]
    return {
        "linked": {k: carino_linked(s) for k, s in sleeves.items()},
        "risk": risk_contributions(look, cov, d["ids"]),
        "carry": expected_carry(sleeves["fx_carry"]["held"][-1], d),
    }


def _worksheet(ctx):
    d, total = ctx["data"], ctx["total"]
    nav = d["cfg"]["run"]["nav"]
    rows = []
    last = len(d["dates"]) - 1
    for j, ident in enumerate(d["ids"]):
        trade = total["target_look_through"][j] - total["look_through"][j]
        usd = trade * nav
        local = usd / d["fx"][d["ccy"][j]][last]
        rows.append(
            [
                ident,
                d["ccy"][j],
                total["look_through"][j],
                total["target_look_through"][j],
                usd,
                local,
            ]
        )
    return rows


def build_pipeline():
    """The model as named tasks; risk is a nested pipeline."""
    risk = Pipeline("risk", [("returns", _returns), ("covariance", _covariance)])
    return Pipeline(
        "model",
        [
            ("data", _load),
            ("risk", risk),
            ("sleeves", _sleeves),
            ("total", _total),
            ("attribution", _attribution),
            ("worksheet", _worksheet),
        ],
    )


def _write(path, header, rows):
    with path.open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(header)
        w.writerows(rows)


def run_model(root):
    """Run the model on the estate at ``root``, write reference/*.csv, return the known answers."""
    root = Path(root)
    ctx = build_pipeline().run({"root": root})
    d, sleeves, total, att = ctx["data"], ctx["sleeves"], ctx["total"], ctx["attribution"]
    ref = root / "reference"
    ref.mkdir(exist_ok=True)
    days = [x.isoformat() for x in d["dates"]]
    names = list(sleeves)
    _write(
        ref / "nav.csv",
        ["date", *names, "total"],
        [
            [days[t], *(sleeves[k]["nav"][t] for k in names), total["nav"][t]]
            for t in range(len(days))
        ],
    )
    for k, s in sleeves.items():
        uni = s["universe"]
        _write(
            ref / f"held_{k}.csv",
            ["date", *uni],
            [[days[t], *s["held"][t]] for t in range(len(days))],
        )
        _write(
            ref / f"pnl_{k}.csv",
            ["date", "price", "fx", "cash", "positioning_fee", "turnover_fee"],
            [
                [
                    days[t],
                    *(
                        s["pnl"][src][t]
                        for src in ("price", "fx", "cash", "positioning_fee", "turnover_fee")
                    ),
                ]
                for t in range(len(days))
            ],
        )
    blend = ctx["covariance"]["blend"]
    _write(
        ref / "covariance_blend.csv",
        ["instrument", *d["ids"]],
        [[i, *blend[j]] for j, i in enumerate(d["ids"])],
    )
    _write(
        ref / "trading_worksheet.csv",
        ["instrument", "currency", "current_weight", "target_weight", "trade_usd", "trade_local"],
        ctx["worksheet"],
    )
    answers = {
        "sleeves": {
            k: {
                "final_nav": float(s["nav"][-1]),
                "rebalances": int(s["rebalances"]),
                "turnover_fee": float(s["pnl"]["turnover_fee"].sum()),
                "positioning_fee": float(s["pnl"]["positioning_fee"].sum()),
                "cash": float(s["pnl"]["cash"].sum()),
                "fx": float(s["pnl"]["fx"].sum()),
                "price": float(s["pnl"]["price"].sum()),
                "linked": att["linked"][k],
            }
            for k, s in sleeves.items()
        },
        "total_final_nav": float(total["nav"][-1]),
        "weekly_rows": int(ctx["covariance"]["weekly"].shape[0]),
        "risk_contributions": att["risk"],
        "expected_carry": att["carry"],
        "tasks_run": ctx["_tasks"],
    }
    return answers
