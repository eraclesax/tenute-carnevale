from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Category, FasciaPrezzo, PrezzoProdotto, Product


class CartTests(TestCase):
    def test_checkout_uses_current_catalog_and_cart_can_be_edited(self):
        category = Category.objects.create(name="Vini", slug="vini")
        product = Product.objects.create(
            name="Vino", slug="vino", category=category, active=True,
            available=True, sku="VINO", price=Decimal("12.50"),
        )
        cart_url = reverse("shop:cart")
        checkout_url = reverse("shop:checkout")
        update_url = reverse("shop:update_cart", args=[product.pk])

        response = self.client.post(product.get_absolute_url(), {"quantity": 2})
        self.assertRedirects(response, cart_url)
        self.assertContains(self.client.get(cart_url), "25,00")
        self.client.post(update_url, {"quantity": 3})
        Product.objects.filter(pk=product.pk).update(price=Decimal("15.00"))
        self.assertContains(self.client.get(checkout_url), "45,00")

        Product.objects.filter(pk=product.pk).update(available=False)
        self.assertRedirects(self.client.get(checkout_url), cart_url)
        self.client.post(update_url, {"remove": "1"})
        self.assertEqual(self.client.session["product_cart"], {})


class CountryPricingTests(TestCase):
    fixtures = ("prodotti_woocommerce",)

    def test_explicit_country_and_default_have_distinct_prices(self):
        product = Product.objects.get(slug="eos")
        fallback = FasciaPrezzo.objects.get(predefinita=True)
        self.assertEqual(PrezzoProdotto.per_paese(product, " it "), product.price)
        self.assertIsNone(PrezzoProdotto.per_paese(product, "FR"))
        PrezzoProdotto.objects.create(prodotto=product, fascia=fallback, importo=Decimal("12.50"))
        self.assertEqual(PrezzoProdotto.per_paese(product, "FR"), Decimal("12.50"))
        self.assertEqual(PrezzoProdotto.per_paese(product, "IT"), product.price)
        self.assertIsNone(PrezzoProdotto.per_paese(product, "XX"))
        self.assertIsNone(PrezzoProdotto.per_paese(product, None))
