# Collateral headroom under a parallel rate shock. A receiver swap loses value when rates rise, and
# that loss is paid from the cash collateral account (the CSA). Headroom is what is left.


def swap_loss(base_mtm, shocked_mtm):
    # a positive number is a loss the CSA must cover
    return max(0.0, base_mtm - shocked_mtm)


def headroom(cash_held, base_mtms, shocked_mtms):
    losses = sum(swap_loss(b, s) for b, s in zip(base_mtms, shocked_mtms, strict=True))
    return cash_held - losses
