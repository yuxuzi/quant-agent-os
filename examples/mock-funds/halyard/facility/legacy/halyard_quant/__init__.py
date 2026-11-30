"""Halyard's legacy research code, written before the platform (untyped on purpose).

The functions the fund's own notebooks have relied on for years. The platform's tools and store
reimplement them; the offline tests check the two agree.
"""

import datetime
import math


def roll_date(expiry, bdays=5):
    day = expiry
    left = bdays
    while left:
        day = day - datetime.timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return day


def held_index(day, rolls):
    for k, roll in enumerate(rolls):
        if day < roll:
            return k
    return len(rolls)


def annual_carry(near_price, far_price, near_expiry, far_expiry):
    days = (far_expiry - near_expiry).days
    return math.log(far_price / near_price) * 365.25 / days


def contract_usd(quantity, multiplier, price, fx):
    return quantity * multiplier * price * fx
