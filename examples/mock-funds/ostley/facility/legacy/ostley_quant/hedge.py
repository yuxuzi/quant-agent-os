# Hedge ratios as the risk pack reports them: hedge sensitivity over liability sensitivity.


def interest_rate_ratio(gilt_pv01, swap_pv01, liability_pv01):
    return (gilt_pv01 + swap_pv01) / liability_pv01


def inflation_ratio(linked_ie01, liability_ie01):
    return linked_ie01 / liability_ie01


def funded_ratio(assets, liabilities):
    return assets / liabilities
