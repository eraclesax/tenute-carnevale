from collections import defaultdict
from decimal import Decimal, ROUND_DOWN

from .shipping import rounded_checkout_cost


CENT = Decimal("0.01")


def vat_multiplier(rate):
    """Converte un’aliquota percentuale nel moltiplicatore da netto a lordo."""
    return 1 + Decimal(rate) / Decimal("100")


def merchandise_weights(lines, packaging_weights=None, *, discounts=None):
    """Raggruppa gli imponibili della merce per aliquota, partendo dai prezzi lordi del carrello."""
    net_amounts = defaultdict(Decimal, packaging_weights or {})
    quantities = defaultdict(int)
    for line in lines:
        rate = Decimal(line["product"].vat_rate)
        quantity = line["quantity"]
        discount = discounts.get(int(line["pk"]), 0) if discounts else 0
        net_amounts[rate] += (line["unit_price"] * quantity - discount) / vat_multiplier(rate)
        quantities[rate] += quantity
    # In un carrello interamente gratuito, il valore netto non dà proporzioni utilizzabili.
    weights = net_amounts if sum(net_amounts.values()) else quantities
    return {rate: value for rate, value in weights.items() if value}


def packing_weights(packing):
    """Raggruppa i costi netti del confezionamento e del riempitivo per aliquota."""
    weights = defaultdict(Decimal)
    for group in packing:
        if group.cost:
            weights[Decimal(group.package.vat_rate)] += group.cost
    return dict(weights)


def shipping_vat_quote(net_cost, weights, *, round_to_unit):
    """Restituisce il costo lordo e le quote per aliquota, riconciliate al centesimo."""
    if not weights:
        return Decimal("0.00"), []
    weight_total = sum(weights.values())
    average_multiplier = sum(weight * vat_multiplier(rate) for rate, weight in weights.items()) / weight_total
    gross = rounded_checkout_cost(net_cost * average_multiplier, round_to_unit)

    # Se pᵢ è la proporzione della merce, xᵢ = pᵢ × netto_totale.
    # Il lordo fissato è netto_totale × Σ(pᵢ × (1 + IVAᵢ)).
    net_total = gross / average_multiplier
    exact_nets = {rate: net_total * weight / weight_total for rate, weight in weights.items()}
    exact_shares = {rate: net * vat_multiplier(rate) for rate, net in exact_nets.items()}
    shares = {rate: share.quantize(CENT, rounding=ROUND_DOWN) for rate, share in exact_shares.items()}
    remaining_cents = int((gross - sum(shares.values())) / CENT)
    remainder_order = sorted(shares, key=lambda rate: (shares[rate] - exact_shares[rate], rate))
    for rate in remainder_order[:remaining_cents]:
        shares[rate] += CENT

    breakdown = []
    for rate, share in sorted(shares.items()):
        # I centesimi residui si riflettono nell’IVA, preservando il netto risolto dove possibile.
        net = min(share, rounded_checkout_cost(exact_nets[rate], False)) if rate else share
        breakdown.append({
            "rate": format(rate, ".2f"), "net": format(net, ".2f"),
            "vat": format(share - net, ".2f"), "gross": format(share, ".2f"),
        })
    return gross, breakdown
