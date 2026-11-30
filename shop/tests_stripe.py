import hashlib
import hmac
import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Order, OrderLine, OrderSettings, Product


@override_settings(
    STRIPE_SECRET_KEY="sk_test_placeholder",
    STRIPE_WEBHOOK_SECRET="whsec_test_placeholder",
    STRIPE_PUBLIC_BASE_URL="https://shop.example.com",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class StripeCheckoutTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name="Vino", slug="vino", price=12, stock_quantity=3)
        self.order = Order.objects.create(
            email="cliente@example.com", customer_type=Order.CustomerType.PRIVATE,
            shipping_method="Standard", subtotal=24, shipping_cost=Decimal("5.50"),
            accepted_at=timezone.now(), stock_reserved=True,
        )
        OrderLine.objects.create(order=self.order, product=self.product, product_name="Vino", quantity=2, unit_price=12)
        self.config = OrderSettings.objects.create(stripe_enabled=True)
        session = self.client.session
        session["checkout_order"] = str(self.order.reference)
        session.save()
        self.payment = reverse("shop:checkout_payment")
        self.webhook = reverse("stripe_webhook")

    @patch("shop.stripe_checkout.stripe.StripeClient")
    def test_stripe_starts_a_single_session_from_the_order_total(self, sdk):
        self.assertContains(self.client.get(self.payment), "Paga con Stripe")
        sessions = sdk.return_value.v1.checkout.sessions
        checkout = SimpleNamespace(id="cs_test_checkout", status="open", url="https://checkout.stripe.com/test")
        sessions.create.return_value = checkout
        sessions.retrieve.return_value = checkout
        self.assertRedirects(
            self.client.post(self.payment, {"method": "stripe"}),
            checkout.url, fetch_redirect_response=False,
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.stripe_session_id, checkout.id)
        self.assertEqual(self.order.status, Order.Status.RECEIVED)
        params = sessions.create.call_args.args[0]
        self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], 2950)
        self.assertEqual(params["metadata"]["tenute_order_reference"], str(self.order.reference))
        self.assertEqual(params["success_url"], "https://shop.example.com/pagamento/metodi/")
        self.assertEqual(
            sessions.create.call_args.kwargs["options"]["idempotency_key"], f"tenute-order-{self.order.reference}",
        )
        self.client.post(self.payment, {"method": "stripe"})
        sessions.create.assert_called_once()
        sessions.retrieve.assert_called_once_with(checkout.id)

    @patch("shop.stripe_checkout.stripe.StripeClient")
    def test_admin_toggle_prevents_new_sessions(self, sdk):
        OrderSettings.objects.filter(pk=1).update(stripe_enabled=False)
        self.assertNotContains(self.client.get(self.payment), "Paga con Stripe")
        self.assertRedirects(self.client.post(self.payment, {"method": "stripe"}), self.payment)
        sdk.assert_not_called()

    def event(self, kind, *, signature_valid=True, **overrides):
        expired = kind == "checkout.session.expired"
        reference = str(self.order.reference)
        data = {
            "id": "evt_test", "object": "event", "type": kind, "livemode": False,
            "data": {"object": {
                "id": "cs_test_checkout", "object": "checkout.session",
                "metadata": {"tenute_order_reference": reference}, "client_reference_id": reference,
                "amount_total": 2950, "currency": "eur", "mode": "payment", "livemode": False,
                "payment_status": "unpaid" if expired else "paid",
                "status": "expired" if expired else "complete",
                **overrides,
            }},
        }
        payload = json.dumps(data)
        now = int(time.time())
        secret = b"whsec_test_placeholder" if signature_valid else b"wrong_secret"
        signature = hmac.new(secret, f"{now}.{payload}".encode(), hashlib.sha256).hexdigest()
        return self.client.post(
            self.webhook, payload, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={now},v1={signature}",
        )

    def test_only_verified_matching_payment_advances_and_sends_one_email(self):
        Order.objects.filter(pk=self.order.pk).update(payment_method="stripe", stripe_session_id="cs_test_checkout")
        self.assertEqual(self.event("checkout.session.completed", signature_valid=False).status_code, 400)
        self.assertEqual(self.event("checkout.session.completed", amount_total=1).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.RECEIVED)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.event("checkout.session.completed").status_code, 200)
            self.assertEqual(self.event("checkout.session.completed").status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PROCESSING)
        self.assertIsNotNone(self.order.payment_confirmed_at)
        self.assertEqual(self.product.stock_quantity, 3)
        self.assertEqual(len(mail.outbox), 1)

    def test_expiration_releases_reserved_stock_exactly_once(self):
        Order.objects.filter(pk=self.order.pk).update(payment_method="stripe", stripe_session_id="cs_test_checkout")
        self.assertEqual(self.event("checkout.session.expired").status_code, 200)
        self.assertEqual(self.event("checkout.session.expired").status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.product.stock_quantity, 5)
