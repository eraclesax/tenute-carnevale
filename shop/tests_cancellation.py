from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Order, OrderLine, Product


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class OrderCancellationTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        self.product = Product.objects.create(shipping_weight_kg=0, name="Vino", slug="vino", price=10, stock_quantity=3)
        self.order = Order.objects.create(
            email="customer@example.com", customer_type=Order.CustomerType.PRIVATE,
            shipping_method="Standard", shipping_cost=0, subtotal=20, stock_reserved=True,
        )
        OrderLine.objects.create(order=self.order, product=self.product, product_name="Vino", quantity=2, unit_price=10)
        self.cancel = reverse("admin:shop_order_cancel", args=[self.order.pk])
        self.change = reverse("admin:shop_order_change", args=[self.order.pk])

    def test_cancel_with_email_saves_reason_and_restores_stock_once(self):
        self.assertContains(self.client.get(self.change), "Annulla ordine")
        self.assertEqual(self.client.get(self.cancel).status_code, 405)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.cancel, {"delivery": "email", "reason": "Indirizzo errato"})
            self.client.post(self.cancel, {"delivery": "email", "reason": "Duplicato"})
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELETED)
        self.assertEqual(self.order.cancellation_reason, "Indirizzo errato")
        self.assertEqual(self.product.stock_quantity, 5)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Indirizzo errato", mail.outbox[0].body)

    def test_database_deletion_does_not_change_stock(self):
        Order.objects.filter(pk=self.order.pk).delete()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)

    def test_cancel_after_stripe_expiry_does_not_restore_stock_twice(self):
        Order.objects.filter(pk=self.order.pk).update(status=Order.Status.CANCELLED, stock_reserved=False)
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=5)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.cancel, {"delivery": "silent"})
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELETED)
        self.assertEqual(self.product.stock_quantity, 5)
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(STRIPE_SECRET_KEY="sk_test_placeholder")
    @patch("shop.stripe_checkout.stripe.StripeClient")
    def test_open_stripe_session_is_closed_before_stock_is_restored(self, sdk):
        Order.objects.filter(pk=self.order.pk).update(payment_method="stripe", stripe_session_id="cs_test_checkout")
        sessions = sdk.return_value.v1.checkout.sessions
        sessions.retrieve.return_value = SimpleNamespace(status="open", payment_status="unpaid")
        sessions.expire.return_value = SimpleNamespace(status="expired", payment_status="unpaid")
        self.client.post(self.cancel, {"delivery": "silent"})
        sessions.expire.assert_called_once_with("cs_test_checkout")
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELETED)
        self.assertEqual(self.product.stock_quantity, 5)
