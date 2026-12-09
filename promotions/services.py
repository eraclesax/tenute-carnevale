from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from django.db.models import Prefetch

from shop.models import Product

from .models import Coupon, Promotion

CENT = Decimal("0.01")


@dataclass(frozen=True)
class AppliedPromotion:
    promotion: Promotion
    amount: Decimal
    lines: dict
    coupon: Coupon | None = None

    @property
    def signature(self):
        return self.promotion.pk, self.promotion.name, self.amount, sorted(self.lines.items()), self.coupon and self.coupon.pk


def promotion_discount(promotion, gross):
    """Calcola lo sconto al centesimo, entro il prezzo dei prodotti ammessi."""
    value = gross * promotion.value / 100 if promotion.discount_type == Promotion.Discount.PERCENT else promotion.value
    return min(gross, value.quantize(CENT, rounding=ROUND_HALF_UP))


def applicable_promotions(product_ids, *, automatic_only=False):
    """Carica le promozioni attive e i relativi prodotti con query aggregate."""
    promotions = Promotion.current().filter(products__in=product_ids).distinct()
    if automatic_only:
        promotions = promotions.filter(kind=Promotion.Kind.AUTOMATIC)
    configured_products = Product.objects.filter(pk__in=product_ids).only("pk")
    return promotions.prefetch_related(Prefetch("products", queryset=configured_products, to_attr="matching_products")).order_by("pk")


def allocate_promotion(promotion, lines, previous_discounts, coupon=None):
    """Ripartisce lo sconto al centesimo sui prodotti ammessi, al netto degli sconti precedenti."""
    eligible = {item.pk: lines[item.pk] for item in promotion.matching_products}
    if sum(line["quantity"] for line in eligible.values()) < promotion.minimum_quantity:
        return None
    bases = {pk: line["total"] - previous_discounts.get(pk, 0) for pk, line in eligible.items()}
    gross = sum(bases.values(), Decimal(0))
    amount = promotion_discount(promotion, gross)
    if not amount:
        return None

    exact = {pk: amount * base / gross for pk, base in bases.items()}
    allocated = {pk: share.quantize(CENT, rounding=ROUND_DOWN) for pk, share in exact.items()}
    remaining = int((amount - sum(allocated.values())) / CENT)
    for pk in sorted(exact, key=lambda pk: (allocated[pk] - exact[pk], pk))[:remaining]:
        allocated[pk] += CENT
    return AppliedPromotion(promotion, amount, allocated, coupon)


def choose_promotions(lines, user, code="", *, lock_coupon=False):
    """Restituisce prima la migliore promozione automatica, poi l’unico coupon eventualmente applicabile."""
    lines = {int(line["pk"]): line for line in lines if line["valid"] and line["product"]}
    coupon = None
    if code:
        coupons = Coupon.objects.select_related("owner")
        if lock_coupon:
            coupons = coupons.select_for_update(of=("self",))
        coupon = coupons.filter(code=code).first()
        if coupon and not coupon.available_to(user):
            coupon = None

    best = None
    coupon_promotion = None
    for promotion in applicable_promotions(lines, automatic_only=coupon is None):
        if promotion.kind == Promotion.Kind.COUPON:
            if coupon and coupon.promotion_id == promotion.pk:
                coupon_promotion = promotion
            continue
        offer = allocate_promotion(promotion, lines, {})
        if offer and (best is None or offer.amount > best.amount):
            best = offer

    applied_coupon = (
        allocate_promotion(coupon_promotion, lines, best.lines if best else {}, coupon)
        if coupon_promotion else None
    )
    return tuple(offer for offer in (best, applied_coupon) if offer)


def add_cart_promotion_details(lines, offers):
    """Aggiunge prezzi netti di sconto e la prossima soglia utile per ogni riga acquistabile."""
    eligible = {int(line["pk"]): line for line in lines if line["valid"] and line["product"]}
    automatic_amount = next((offer.amount for offer in offers if not offer.coupon), Decimal(0))
    next_thresholds = {}
    for promotion in applicable_promotions(eligible, automatic_only=True):
        product_ids = [product.pk for product in promotion.matching_products]
        missing = promotion.minimum_quantity - sum(eligible[pk]["quantity"] for pk in product_ids)
        if missing <= 0:
            continue
        for pk in product_ids:
            line = eligible[pk]
            target = line["quantity"] + missing
            if target > line["limit"]:
                continue
            hypothetical = {**eligible, pk: {**line, "quantity": target, "total": line["unit_price"] * target}}
            offer = allocate_promotion(promotion, hypothetical, {})
            if offer and offer.amount > automatic_amount:
                candidate = (target, -offer.amount, promotion.pk, promotion)
                previous = next_thresholds.get(pk)
                if previous is None or candidate < previous:
                    next_thresholds[pk] = candidate

    for pk, line in eligible.items():
        discount = sum((offer.lines.get(pk, 0) for offer in offers), Decimal(0))
        if discount:
            line["has_discount"] = True
            line["discounted_total"] = line["total"] - discount
        if pk in next_thresholds:
            quantity, negative_amount, _, promotion = next_thresholds[pk]
            line["next_promotion"] = {
                "quantity": quantity, "amount": -negative_amount, "promotion": promotion,
            }


def decorate_products(products):
    """Ordina le offerte per soglia e mostra la più vantaggiosa alla prima soglia."""
    products = list(products)
    by_id = {product.pk: product for product in products if product.purchasable_quantity}
    tiers = {pk: [] for pk in by_id}
    for promotion in applicable_promotions(by_id, automatic_only=True):
        for item in promotion.matching_products:
            product = by_id[item.pk]
            minimum = promotion.minimum_quantity
            discount = promotion_discount(promotion, product.unit_price * minimum)
            if discount:
                tiers[item.pk].append((minimum, -discount, promotion.pk, promotion))

    for pk, product in by_id.items():
        offers = sorted(tiers[pk])
        if offers:
            product.offer_tiers = [offer[3] for offer in offers]
            minimum, negative_discount, _, promotion = offers[0]
            product.offer_promotion = promotion
            product.offer_price = product.unit_price + negative_discount if minimum == 1 else None
    return products
