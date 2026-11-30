from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Category, Product, Variant


class CartTests(TestCase):
    def test_checkout_uses_current_catalog_and_cart_can_be_edited(self):
        category = Category.objects.create(name="Vini", slug="vini")
        product = Product.objects.create(name="Vino", slug="vino", category=category, active=True)
        variant = Variant.objects.create(product=product, name="Bottiglia", sku="VINO", price=Decimal("12.50"))
        cart_url = reverse("shop:cart")
        checkout_url = reverse("shop:checkout")
        update_url = reverse("shop:update_cart", args=[variant.pk])

        response = self.client.post(product.get_absolute_url(), {"variant": variant.pk, "quantity": 2})
        self.assertRedirects(response, cart_url)
        self.assertContains(self.client.get(cart_url), "25,00")
        self.client.post(update_url, {"quantity": 3})
        Variant.objects.filter(pk=variant.pk).update(price=Decimal("15.00"))
        self.assertContains(self.client.get(checkout_url), "45,00")

        Variant.objects.filter(pk=variant.pk).update(active=False)
        self.assertRedirects(self.client.get(checkout_url), cart_url)
        self.client.post(update_url, {"remove": "1"})
        self.assertEqual(self.client.session["cart"], {})
