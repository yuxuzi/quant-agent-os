"""Position states that persist: hysteresis bands, and a hold state machine with a minimum hold.

Conventions, for every state here: a state is -1 (short), 0 (flat), or 1 (long), per asset per bar,
and it is known at the close of its bar. Row t uses rows at or before t only.

- `hysteresis`: a score sets the state to its sign when ``|score| > on``, to 0 when ``|score| <
  off``,
  and otherwise keeps the previous state. A NaN score keeps the previous state. ``initial`` is the
  state before row 0 (one value, or one per asset). ``off`` must not exceed ``on``.
- `hold_state`: a long/short/flat machine. Each row, a position that is held can exit (long on
  ``exit_long``, short on ``exit_short``) only once it has been held at least ``min_hold`` rows: an
  entry on row e lets an exit on row e + ``min_hold`` act. A flat asset enters long on
  ``entry_long``
  or short on ``entry_short``, including on the row it has just exited. Both entries on one row
  leave
  it flat. ``blocked`` suppresses entries, never exits. An exit on a row and an entry the same row
  are both acted on, in that order.
"""

from __future__ import annotations

import math

import numpy as np

from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.signals._ewm import _panel


def hysteresis(
    score: FloatArray,
    on: float,
    off: float,
    *,
    initial: float | FloatArray = 0.0,
) -> FloatArray:
    """The state of each asset under an entry band ``on`` and an exit band ``off``."""
    if not (math.isfinite(on) and math.isfinite(off) and 0.0 <= off <= on):
        raise ValueError(f"needs 0 <= off <= on; got off={off} and on={on}.")
    panel = _panel(score)
    state = np.broadcast_to(np.asarray(initial, dtype=np.float64), (panel.shape[1],)).copy()
    if not np.isin(state, (-1.0, 0.0, 1.0)).all():
        raise ValueError(f"initial is a state of -1, 0, or 1 per asset; got {initial!r}.")
    result: FloatArray = np.empty(panel.shape, dtype=np.float64)
    for row in range(panel.shape[0]):
        values = panel[row]
        magnitude = np.abs(values)
        with np.errstate(invalid="ignore"):
            long_on = magnitude > on
            flat = magnitude < off
        new = np.where(long_on, np.sign(values), np.where(flat, 0.0, state))
        state = np.where(np.isnan(values), state, new)
        result[row] = state
    return result


def hold_state(
    entry_long: BoolArray,
    entry_short: BoolArray,
    exit_long: BoolArray,
    exit_short: BoolArray,
    *,
    min_hold: int,
    blocked: BoolArray | None = None,
) -> FloatArray:
    """The long, short, or flat state of each asset, with a minimum hold before an exit.

    All the signals are bars by assets booleans of one shape. See the module docstring for the
    rules.
    """
    if isinstance(min_hold, bool) or not isinstance(min_hold, int) or min_hold < 0:
        raise ValueError(f"min_hold is a count of rows, at least 0; got {min_hold!r}.")
    signals = [
        np.asarray(item, dtype=bool) for item in (entry_long, entry_short, exit_long, exit_short)
    ]
    shape = signals[0].shape
    if len(shape) != 2 or any(item.shape != shape for item in signals):
        raise ValueError(
            f"the signals need one bars by assets shape; got {[s.shape for s in signals]}."
        )
    gate = np.zeros(shape, dtype=bool) if blocked is None else np.asarray(blocked, dtype=bool)
    if gate.shape != shape:
        raise ValueError(f"blocked needs the signals' shape {shape}; got {gate.shape}.")
    enter_long, enter_short, leave_long, leave_short = signals
    result: FloatArray = np.zeros(shape, dtype=np.float64)
    state = np.zeros(shape[1], dtype=np.float64)
    entered = np.zeros(shape[1], dtype=np.int64)  # the row each held position was entered on
    for row in range(shape[0]):
        held = row - entered
        exits = ((state == 1.0) & leave_long[row] | (state == -1.0) & leave_short[row]) & (
            held >= min_hold
        )
        state = np.where(exits, 0.0, state)
        open_ = (state == 0.0) & ~gate[row]
        longs = open_ & enter_long[row] & ~enter_short[row]
        shorts = open_ & enter_short[row] & ~enter_long[row]
        state = np.where(longs, 1.0, np.where(shorts, -1.0, state))
        started = longs | shorts
        entered = np.where(started, row, entered)
        result[row] = state
    return result
