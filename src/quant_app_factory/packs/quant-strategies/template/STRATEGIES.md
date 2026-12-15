# Strategies

Generated from `store.py` by `strategies card`. The figures are the strategies' own
statements of what they do: research, not orders.

| Name | Version | Convention | Limits | Parameters | Spec hash |
| --- | --- | --- | --- | --- | --- |
| `equal_weight` | 1.0.0 | One over n for each asset with a finite last return; fully invested; traded one bar after the close. | long only; gross at most 1 | none | `b51aaa2dd0abadce6691f8b6fe0a104e8b2ee24845aa4cb9b7762fcf27fcfefc` |
| `inverse_volatility` | 1.0.0 | Weights proportional to 1 over the sample (ddof 1) volatility of simple returns over 63 bars; fully invested; traded one bar after the close. | long only; gross at most 1 | lookback=63 | `dc27d710e426b275b7d504331b0a11b2ee9941aa0ee7de10971424c4202328e6` |
| `momentum` | 1.0.0 | Equal weight on the top fifth by compounded return over 63 bars; no cap; traded one bar after the close. | long only; gross at most 1 | lookback=63, quantiles=5 | `3463a1fe3c9f23c1886c6d97bd98d29073142869bb170fbecad52bb418ff28fd` |
| `minimum_variance` | 1.0.0 | Minimum variance of the sample covariance (ddof 1) of simple returns over 126 bars; long only, each weight at most 0.4, fully invested; SLSQP; traded one bar after the close. | long only; each weight at most 0.4; net 1 | lookback=126, max_weight=0.4 | `7736992a4c2d01423106c575e860f4e772cfbe0e823cf9aba0e240adbd5e0de4` |
| `risk_parity` | 1.0.0 | Equal risk contributions on the sample covariance (ddof 1) of simple returns over 126 bars; long only, fully invested; SLSQP; traded one bar after the close. | long only; net 1 | lookback=126 | `e2dc058f2d2b319aed21e8c3dd2e05b0a278f38077da3818f656353746dfec51` |
