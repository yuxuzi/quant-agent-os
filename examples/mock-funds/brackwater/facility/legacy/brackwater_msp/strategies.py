"""Strategy targets: weights of NAV for a sleeve's universe at close ``t``, from data up to ``t``.

The trend sleeve's signal is an expression in the configuration, evaluated as written.
"""

import numpy as np

from .covariance import ewma


def _scale_to_risk(raw, cov, target, cap):
    vol = float(np.sqrt(max(raw @ cov @ raw, 0.0)))
    if vol == 0.0:
        return raw * 0.0
    w = raw * target / vol
    gross = np.abs(w).sum()
    return w * cap / gross if gross > cap else w


def carry(t, cols, spec, d, r, cov):
    diff = np.array([d["rates"][d["ccy"][j]][t] - d["rates"]["USD"][t] for j in cols])
    raw = diff - diff.mean()
    raw = raw / np.abs(raw).sum()
    return _scale_to_risk(raw, cov, spec["risk_target"], spec["gross_cap"])


def expression(t, cols, spec, d, r, cov):
    logpx = np.log(d["px"][: t + 1, cols])
    names = {f"mom_{k}": logpx[-1] - logpx[-1 - k] for k in (21, 63, 126)}
    signal = eval(spec["expression"], {"np": np}, names)
    vol = np.sqrt(np.diag(cov))
    raw = signal / 3.0 / vol
    return _scale_to_risk(raw, cov, spec["risk_target"], spec["gross_cap"])


def inverse_vol(t, cols, spec, d, r, cov):
    vol = np.sqrt(np.diag(cov))
    w = 1.0 / vol
    return w / w.sum()


def sleeve_covariance(t, cols, r):
    """EWMA (63-day half-life) of the sleeve's USD returns up to ``t``, annualised at 252."""
    return ewma(r["usd"][1 : t + 1][:, cols], 252, 63)


TARGETS = {"carry": carry, "expression": expression, "inverse_vol": inverse_vol}
