# Zero curve helpers used by the risk pack. Rates are continuously compounded, tenors in years.
import math

TENORS = [1, 2, 3, 5, 7, 10, 15, 20, 30, 50]


def zero_rate(tenors, rates, t):
    # linear in tenor, flat beyond the last point; the pack never extrapolates below 1y
    if t <= tenors[0]:
        return rates[0]
    for i in range(1, len(tenors)):
        if t <= tenors[i]:
            w = (t - tenors[i - 1]) / (tenors[i] - tenors[i - 1])
            return rates[i - 1] + w * (rates[i] - rates[i - 1])
    return rates[-1]


def discount(tenors, rates, t):
    return math.exp(-zero_rate(tenors, rates, t) * t)


def breakeven(tenors, nominal, real, t):
    # inflation breakeven is nominal minus real, both continuously compounded
    return zero_rate(tenors, nominal, t) - zero_rate(tenors, real, t)
