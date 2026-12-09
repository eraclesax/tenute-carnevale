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


def choose_promotion(lines, user, code="", *, lock_coupon=False):
    """Sceglie un solo sconto e ripartisce i centesimi sulle righe ammesse."""
    lines = {int(line["pk"]): line for line in lines if line["valid"] and line["product"]}
    coupon = None
    if code:
        coupons = Coupon.objects.select_related("owner")
        if lock_coupon:
            coupons = coupons.select_for_update(of=("self",))
        coupon = coupons.filter(code=code).first()
        if coupon and not coupon.available_to(user):
            coupon = None
    eligible_coupon = False
    best = None
    for promotion in applicable_promotions(lines, automatic_only=coupon is None):
        selected_coupon = coupon if promotion.kind == Promotion.Kind.COUPON else None
        if promotion.kind == Promotion.Kind.COUPON and (not coupon or coupon.promotion_id != promotion.pk):
            continue
        eligible = {item.pk: lines[item.pk] for item in promotion.matching_products}
        if sum(line["quantity"] for line in eligible.values()) < promotion.minimum_quantity:
            continue
        gross = sum((line["total"] for line in eligible.values()), Decimal(0))
        amount = promotion_discount(promotion, gross)
        if not amount:
            continue
        eligible_coupon |= selected_coupon is not None
        # A parità di sconto si conserva il coupon per un acquisto futuro.
        if best and (best.amount > amount or (best.amount == amount and selected_coupon)):
            continue
        exact = {pk: amount * line["total"] / gross for pk, line in eligible.items()}
        allocated = {pk: share.quantize(CENT, rounding=ROUND_DOWN) for pk, share in exact.items()}
        remaining = int((amount - sum(allocated.values())) / CENT)
        for pk in sorted(exact, key=lambda pk: (allocated[pk] - exact[pk], pk))[:remaining]:
            allocated[pk] += CENT
        best = AppliedPromotion(promotion, amount, allocated, selected_coupon)
    return best, eligible_coupon


def decorate_products(products):
    """Aggiunge a ogni prodotto l’offerta automatica più vantaggiosa per una singola unità."""
    products = list(products)
    by_id = {product.pk: product for product in products if product.purchasable_quantity}
    for promotion in applicable_promotions(by_id, automatic_only=True):
        for item in promotion.matching_products:
            product = by_id[item.pk]
            discount = promotion_discount(promotion, product.unit_price)
            previous = getattr(product, "offer", None)
            if discount and (previous is None or (promotion.minimum_quantity == 1, discount) > previous[0]):
                product.offer = ((promotion.minimum_quantity == 1, discount), promotion)
                product.offer_promotion = promotion
                product.offer_price = product.unit_price - discount if promotion.minimum_quantity == 1 else None
    return products
