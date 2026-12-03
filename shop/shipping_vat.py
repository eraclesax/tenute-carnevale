from collections import defaultdict
from decimal import Decimal, ROUND_DOWN

from .shipping import rounded_checkout_cost


CENT = Decimal("0.01")


def vat_multiplier(rate):
    """Converte un’aliquota percentuale nel moltiplicatore da netto a lordo."""
    return 1 + Decimal(rate) / Decimal("100")


def merchandise_weights(lines):
    """Raggruppa gli imponibili della merce per aliquota, partendo dai prezzi lordi del carrello."""
    net_amounts = defaultdict(Decimal)
    quantities = defaultdict(int)
    for line in lines:
        rate = Decimal(line["product"].vat_rate)
        quantity = line["quantity"]
        net_amounts[rate] += line["unit_price"] * quantity / vat_multiplier(rate)
        quantities[rate] += quantity
    # In un carrello interamente gratuito, il valore netto non dà proporzioni utilizzabili.
    weights = net_amounts if sum(net_amounts.values()) else quantities
    return {rate: value for rate, value in weights.items() if value}


def shipping_vat_quote(net_cost, weights, *, round_to_unit):
    """Restituisce il costo lordo e le quote per aliquota, riconciliate al centesimo."""
    weight_total = sum(weights.values())
    gross_weights = {rate: weight * vat_multiplier(rate) for rate, weight in weights.items()}
    gross_weight_total = sum(gross_weights.values())
    gross = rounded_checkout_cost(net_cost * gross_weight_total / weight_total, round_to_unit)

    # Dopo l’arrotondamento all’euro, ripartisce il lordo usando di nuovo i pesi netti della merce.
    share_weights = weights if round_to_unit else gross_weights
    share_total = weight_total if round_to_unit else gross_weight_total
    exact_shares = {rate: gross * weight / share_total for rate, weight in share_weights.items()}
    shares = {rate: share.quantize(CENT, rounding=ROUND_DOWN) for rate, share in exact_shares.items()}
    remaining_cents = int((gross - sum(shares.values())) / CENT)
    remainder_order = sorted(shares, key=lambda rate: (shares[rate] - exact_shares[rate], rate))
    for rate in remainder_order[:remaining_cents]:
        shares[rate] += CENT

    breakdown = []
    for rate, share in sorted(shares.items()):
        net = rounded_checkout_cost(share / vat_multiplier(rate), False)
        breakdown.append({
            "rate": format(rate, ".2f"), "net": format(net, ".2f"),
            "vat": format(share - net, ".2f"), "gross": format(share, ".2f"),
        })
    return gross, breakdown
