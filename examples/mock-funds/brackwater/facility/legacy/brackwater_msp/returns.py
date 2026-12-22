"""Resampled returns. Weekly non-overlapping returns annualise at 52; five-day returns sampled
every day (overlapping) annualise at 252 / 5."""

WEEKLY = 52
OVERLAP_5 = 252 / 5


def week_ends(dates):
    """Index of the last date of each week; the last week counts only if it ended on Friday."""
    keys = [d.isocalendar()[:2] for d in dates]
    ends = [i for i in range(len(dates) - 1) if keys[i] != keys[i + 1]]
    if dates[-1].weekday() == 4:
        ends.append(len(dates) - 1)
    return ends


def weekly_returns(levels, dates):
    ends = week_ends(dates)
    sampled = levels[ends]
    return sampled[1:] / sampled[:-1] - 1.0


def overlapping_returns(levels, horizon):
    return levels[horizon:] / levels[:-horizon] - 1.0
