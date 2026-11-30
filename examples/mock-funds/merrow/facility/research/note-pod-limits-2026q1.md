# Pod limits: how we set them (fictional)

Author: central risk. Date: 2026-02-10.

Every pod runs under four limits set by central risk: gross exposure at most 2.0 of NAV, net exposure
at most 0.30 in absolute value, ex-ante beta at most 0.5, and a drawdown stop at -5% from the pod's
running peak. Warnings come at gross 1.8, net 0.25, beta 0.4, and a drawdown of -4%.

A pod that breaches its stop is reduced to half its gross until the PM and risk agree a plan. A breach
of net exposure is reported the same day. We measure drawdown on daily net returns, from the first
day's wealth, so a loss on the first day counts.

Realised beta is the slope of the pod's daily returns on the market factor over the trailing 60 days.
We report it beside the ex-ante beta, and the two can differ by a wide margin when a pod's names have
moved away from their historical betas.
