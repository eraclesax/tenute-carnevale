from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from shop.models import Product

from .models import Coupon, Promotion, ReferralCustomer


class CouponAdminTests(TestCase):
    def test_staff_generates_multiple_codes_for_an_offline_customer(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        now = timezone.now()
        promotion = Promotion.objects.create(
            name="Passaparola", kind=Promotion.Kind.COUPON, value=10,
            starts_at=now, ends_at=now + timedelta(days=1),
        )
        customer = ReferralCustomer.objects.create(name="Cliente offline")
        url = reverse("admin:promotions_generate", args=[promotion.pk])
        self.assertContains(self.client.get(url), "Numero di coupon")
        result = self.client.post(url, {"quantity": 3, "owner": customer.pk, "max_uses": 2})
        self.assertEqual(result.status_code, 302)
        codes = Coupon.objects.filter(promotion=promotion, owner=customer, max_uses=2)
        self.assertEqual(len(set(codes.values_list("code", flat=True))), 3)

class ProductPromotionTests(TestCase):
    def test_catalog_prefers_lowest_quantity_and_detail_lists_every_tier(self):
        product = Product.objects.create(
            name="Vino", slug="vino-promozione", price=10, stock_quantity=20,
            available=True, active=True, shipping_weight_kg=0,
        )
        now = timezone.now()
        for name, minimum, value in (("Scorta", 12, 7), ("Prima soglia debole", 6, 3), ("Prima soglia", 6, 5)):
            promotion = Promotion.objects.create(
                name=name, minimum_quantity=minimum, value=value,
                theme=Promotion.Theme.CHRISTMAS if name == "Prima soglia" else Promotion.Theme.STANDARD,
                starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=1), active=True,
            )
            promotion.products.add(product)
        catalog = self.client.get(reverse("shop:catalog"))
        self.assertContains(catalog, "Prima soglia")
        self.assertNotContains(catalog, "Prima soglia debole")
        self.assertNotContains(catalog, "Scorta")
        self.assertContains(catalog, "promotion-christmas-card", count=1)
        detail = self.client.get(product.get_absolute_url())
        self.assertContains(detail, 'data-minimum="12"')
        self.assertContains(detail, "promotion-christmas-tier", count=1)
        self.assertEqual(
            [offer.name for offer in detail.context["product"].offer_tiers],
            ["Prima soglia", "Prima soglia debole", "Scorta"],
        )

        self.client.post(product.get_absolute_url(), {"quantity": 5})
        cart = reverse("shop:cart")
        update = reverse("shop:update_cart", args=[product.pk])
        before_threshold = self.client.get(cart)
        self.assertContains(before_threshold, "Raggiungi 6 unità per ottenere uno sconto del 5%.")
        self.assertNotContains(before_threshold, "cart-discounted-total")
        self.assertContains(before_threshold, "promotion-christmas-mark", count=1)

        first_threshold = self.client.post(update, {"quantity": 6}, follow=True)
        self.assertContains(first_threshold, "Raggiungi 12 unità per ottenere uno sconto del 7%.")
        self.assertContains(first_threshold, '<strong class="cart-discounted-total">57,00 €</strong>', html=True)

        final_threshold = self.client.post(update, {"quantity": 12}, follow=True)
        self.assertNotContains(final_threshold, "cart-promotion-hint")
        self.assertContains(final_threshold, '<strong class="cart-discounted-total">111,60 €</strong>', html=True)
