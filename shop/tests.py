import hashlib
import hmac
import json
import time
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from accounts.models import ItalianLocality
from promotions.models import Coupon, CouponUse, Promotion, ReferralCustomer
from mail.models import NotificationSettings
from product_packaging.ecoparcel import EcoparcelError
from product_packaging.models import Confezione, PaeseZonaSpedizione, ServizioSpedizione, TariffaSpedizione, ZonaSpedizione

from .models import Category, EcoparcelDraft, FasciaPrezzo, PaeseFasciaPrezzo, Order, OrderSettings, PrezzoProdotto, Product, Recensione, StripeCheckoutDraft
from .order_workflow import advance_order, next_step


def make_package(*products, **options):
    package = Confezione.objects.create(**{
        "nome": "Scatola", "disponibile": True, "stock_quantity": 5, "capacita": 6,
        "costo": 0, "peso": 0, "altezza": 20, "larghezza": 20, "lunghezza": 20,
        **options,
    })
    package.prodotti.add(*products)
    return package


class CatalogTests(TestCase):
    def test_catalog_orders_by_position_then_name(self):
        category = Category.objects.create(name="Vini", slug="vini")
        for index, (name, position) in enumerate((("Alba", None), ("Zeta", 2), ("Delta", 1), ("Beta", 2))):
            product = Product.objects.create(
                name=name, slug=f"vino-{index}", price=10, active=True, shipping_weight_kg=0,
                shop_position=position,
            )
            product.categories.add(category)
        for url in (reverse("shop:catalog"), category.get_absolute_url()):
            with self.subTest(url=url):
                self.assertEqual(
                    [item.name for item in self.client.get(url).context["products"]],
                    ["Delta", "Beta", "Zeta", "Alba"],
                )

    def test_category_filter_and_low_stock_display(self):
        category = Category.objects.create(name="Vini", slug="vini")
        product = Product.objects.create(
            shipping_weight_kg=0,
            name="Vino test", slug="vino-test", product_type="Vino rosso", price=10,
            active=True, available=True, stock_quantity=3, low_stock_threshold=4,
        )
        product.categories.add(category)
        Product.objects.create(shipping_weight_kg=0, name="Olio test", slug="olio-test", price=10, active=True)
        url = reverse("shop:catalog")
        params = {"category": category.slug, "q": "Vino"}
        response = self.client.get(url, params)
        self.assertContains(response, "Vino rosso")
        self.assertContains(response, "Quasi esaurito")
        self.assertNotContains(response, "Olio test")

        product.stock_quantity = 4
        product.save(update_fields=["stock_quantity"])
        self.assertNotContains(self.client.get(url, params), "Quasi esaurito")

        product.stock_quantity = 0
        product.save(update_fields=["stock_quantity"])
        response = self.client.get(url, params)
        self.assertContains(response, "Al momento non disponibile.")
        self.assertNotContains(response, "Quasi esaurito")


    def test_quick_add_respects_stock_and_supports_normal_form_submission(self):
        product = Product.objects.create(
            shipping_weight_kg=0,
            name="Vino test", slug="vino-test", price=10,
            active=True, available=True, stock_quantity=2,
        )
        url = reverse("shop:add_catalog_product", args=[product.slug])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url, headers={"Accept": "application/json"})
        self.assertEqual(response.json()["cart_count"], 1)
        self.assertRedirects(self.client.post(url), reverse("shop:cart"))
        response = self.client.post(url, headers={"Accept": "application/json"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.session["product_cart"], {str(product.pk): 2})
        self.assertEqual(self.client.session["cart_prices"], {str(product.pk): "10.00"})


    def test_product_detail_renders_safe_formatting_and_counts_reactions_once(self):
        product = Product.objects.create(
            shipping_weight_kg=0,
            name="Vino test", slug="vino-test", price=10, active=True,
            description='<h2 style="color: red">Profilo</h2><ul><li>Fruttato</li></ul>'
                        '<script>alert(1)</script><a href="javascript:alert(2)">test</a>',
        )
        response = self.client.get(product.get_absolute_url())
        self.assertContains(response, '<h2 style="color:red">Profilo</h2>')
        self.assertContains(response, "<ul><li>Fruttato</li></ul>")
        self.assertNotContains(response, "alert(")
        like_url = reverse("shop:like_product", args=[product.slug])
        share_url = reverse("shop:share_product", args=[product.slug])
        for _ in range(2):
            self.assertRedirects(self.client.post(like_url), f"{product.get_absolute_url()}#reazioni")
            self.assertEqual(self.client.post(share_url).json()["shares"], 1)
        product.refresh_from_db()
        self.assertEqual((product.likes, product.shares), (1, 1))


class CartTests(TestCase):
    def test_checkout_uses_current_catalog_and_cart_can_be_edited(self):
        category = Category.objects.create(name="Vini", slug="vini")
        product = Product.objects.create(
            shipping_weight_kg=0,
            name="Vino", slug="vino", active=True,
            available=True, stock_quantity=10, sku="VINO", price=Decimal("12.50"),
        )
        product.categories.add(category)
        make_package(product)
        cart_url = reverse("shop:cart")
        checkout_url = reverse("shop:checkout")
        update_url = reverse("shop:update_cart", args=[product.pk])

        response = self.client.post(product.get_absolute_url(), {"quantity": 2})
        self.assertRedirects(response, cart_url)
        self.assertContains(self.client.get(cart_url), "25,00")
        self.client.post(update_url, {"quantity": 3})
        Product.objects.filter(pk=product.pk).update(price=Decimal("15.00"))
        self.assertRedirects(self.client.get(checkout_url), cart_url, fetch_redirect_response=False)
        updated_cart = self.client.get(cart_url)
        self.assertContains(updated_cart, "45,00")
        self.assertContains(updated_cart, "Il prezzo di questo prodotto è cambiato.")
        self.assertContains(self.client.get(checkout_url), "45,00")

        Product.objects.filter(pk=product.pk).update(stock_quantity=1)
        self.assertRedirects(self.client.get(checkout_url), cart_url, fetch_redirect_response=False)
        self.assertContains(self.client.get(cart_url), "Restano 1 unità.")
        self.client.post(update_url, {"quantity": 1})
        self.assertContains(self.client.get(checkout_url), "15,00")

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


class ProductDetailTests(TestCase):
    fixtures = ("prodotti_woocommerce",)

    def test_categories_gallery_and_related_are_usable(self):
        product = Product.objects.get(slug="eos")
        extra = Category.objects.create(name="Selezione", slug="selezione")
        product.categories.add(extra)
        listing = self.client.get(extra.get_absolute_url())
        detail = self.client.get(product.get_absolute_url())

        self.assertContains(listing, product.thumbnail.url)
        self.assertNotContains(detail, product.thumbnail.url)
        self.assertContains(detail, "Scheda tecnica")
        self.assertContains(detail, "Prodotti correlati")
        self.assertEqual(product.immagini.count(), 2)
        for image in product.immagini.all():
            self.assertContains(detail, image.immagine.url)

    def test_review_requires_valid_rating_and_keeps_email_private(self):
        product = Product.objects.get(slug="eos")
        url = product.get_absolute_url()
        data = {
            "action": "review", "nome_utente": "Maria", "email": "maria@example.com",
            "descrizione": "Ottima bottiglia", "rating": 6,
            "approvata": "true", "acquisto_verificato": "true",
        }
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(Recensione.objects.exists())
        data["rating"] = 5
        response = self.client.post(url, data)
        self.assertEqual(response.url, f"{url}#recensioni")
        review = Recensione.objects.get()
        self.assertFalse(review.approvata)
        self.assertFalse(review.acquisto_verificato)
        self.assertNotContains(self.client.get(url), data["descrizione"])
        review.approvata = True
        review.save()
        self.assertContains(self.client.get(url), data["descrizione"])
        self.assertNotContains(self.client.get(url), data["email"])


class PersistentCartTests(TestCase):
    def test_session_cookie_restores_cart_and_rejects_excess_stock(self):
        product = Product.objects.create(
            shipping_weight_kg=0,
            name="Vino", slug="vino", price=10, active=True, available=True, stock_quantity=2,
        )
        response = self.client.post(product.get_absolute_url(), {"quantity": 2})
        self.assertRedirects(response, reverse("shop:cart"))
        cookie = response.cookies[settings.SESSION_COOKIE_NAME]
        self.assertEqual(int(cookie["max-age"]), 14 * 24 * 60 * 60)
        returning = Client()
        returning.cookies[settings.SESSION_COOKIE_NAME] = cookie.value
        cart_url = reverse("shop:cart")
        self.assertContains(returning.get(cart_url), "20,00")
        self.assertIn("no-store", returning.get(cart_url)["Cache-Control"])
        self.assertContains(
            returning.post(product.get_absolute_url(), {"quantity": 1}),
            "La quantità richiesta supera quella disponibile.",
        )
        product.delete()
        self.assertContains(returning.get(cart_url), "Prodotto non più disponibile")
        self.assertRedirects(returning.get(reverse("shop:checkout")), cart_url, fetch_redirect_response=False)


class CheckoutFormTests(TestCase):
    def setUp(self):
        ItalianLocality.objects.create(postal_code="85022", city="Barile", province="Potenza")
        self.item = Product.objects.create(
            name="Vino", slug="vino", price=10, active=True, available=True, stock_quantity=3,
            shipping_weight_kg=Decimal("0.800"),
        )
        self.package = make_package(self.item)
        self.client.post(self.item.get_absolute_url(), {"quantity": 2})
        self.checkout = reverse("shop:checkout")
        self.shipping = reverse("shop:checkout_shipping")
        self.payment = reverse("shop:checkout_payment")
        zone = ZonaSpedizione.objects.create(nome="Italia")
        PaeseZonaSpedizione.objects.create(paese="IT", zona=zone)
        service = ServizioSpedizione.objects.create(corriere="Corriere", nome="Standard", attivo=True)
        TariffaSpedizione.objects.create(servizio=service, zona=zone, fino_a_kg=1, formula_importo="5")
        self.rate = TariffaSpedizione.objects.create(servizio=service, zona=zone, fino_a_kg=2, formula_importo="7")
        self.address = {
            "email": "mario@example.com", "phone": "+39 0123 456789",
            "shipping_first_name": "Mario", "shipping_last_name": "Rossi",
            "shipping_address_line_1": "Via Roma 25", "shipping_city": "Barile",
            "shipping_country": "IT", "shipping_postal_code": "85022",
            "shipping_region": "Potenza", "shipping_address_line_2": "Piano 1",
            "billing_address_line_1": "Via Roma 25", "billing_city": "Barile", "billing_country": "IT",
            "billing_region": "Potenza", "billing_postal_code": "85022", "billing_address_line_2": "Piano 1",
        }

    def start_card_checkout(self, sdk, *, auto_accept=False):
        OrderSettings.objects.create(stripe_enabled=True, auto_accept_orders=auto_accept)
        sdk.return_value.v1.checkout.sessions.create.return_value = SimpleNamespace(
            id="cs_test_draft", status="open", url="https://checkout.stripe.com/test",
        )
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi",
            "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            self.assertRedirects(self.client.post(self.shipping, {"method": method, "payment": "stripe"}),
                                 "https://checkout.stripe.com/test", fetch_redirect_response=False)
        self.assertEqual(len(callbacks), 1)
        self.assertFalse(Order.objects.exists())
        self.assertEqual(self.client.session["product_cart"], {str(self.item.pk): 2})
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 1)
        return StripeCheckoutDraft.objects.get()

    def send_card_event(self, draft, *, paid, **overrides):
        payload = json.dumps({
            "type": "checkout.session.completed" if paid else "checkout.session.expired", "livemode": False,
            "data": {"object": {
                "id": "cs_test_draft", "object": "checkout.session", "mode": "payment",
                "client_reference_id": str(draft.reference), "currency": "eur", "amount_total": draft.amount_cents,
                "metadata": {"tenute_checkout_reference": str(draft.reference)},
                "status": "complete" if paid else "expired", "payment_status": "paid" if paid else "unpaid",
                "payment_intent": "pi_paid" if paid else None, **overrides,
            }},
        })
        signed_at = int(time.time())
        signature = hmac.new(b"whsec_checkout", f"{signed_at}.{payload}".encode(), hashlib.sha256).hexdigest()
        self.assertEqual(Client().post(
            reverse("stripe_webhook"), payload, content_type="application/json",
            HTTP_STRIPE_SIGNATURE=f"t={signed_at},v1={signature}",
        ).status_code, 200)

    @override_settings(STRIPE_SECRET_KEY="sk_test_checkout", STRIPE_WEBHOOK_SECRET="whsec_checkout",
                       STRIPE_PUBLIC_BASE_URL="https://shop.example.com",
                       EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    @patch("shop.stripe_checkout.stripe.StripeClient")
    def test_card_creates_order_only_after_payment_and_review_follows(self, sdk):
        owner = get_user_model().objects.create_user(
            "titolare", email=self.address["email"], verified_email=self.address["email"],
        )
        draft = self.start_card_checkout(sdk)
        self.assertContains(self.client.get(reverse("shop:cart")), "pagamento con carta in sospeso")
        self.client.post(self.item.get_absolute_url(), {"quantity": 1})
        self.assertEqual(self.client.session["product_cart"], {str(self.item.pk): 3})
        self.send_card_event(draft, paid=True, amount_total=1)
        self.assertFalse(Order.objects.exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.send_card_event(draft, paid=True)
            self.send_card_event(draft, paid=True)
        order = Order.objects.get()
        self.assertEqual(order.user_id, owner.pk)
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.assertIsNone(order.accepted_at)
        self.assertIsNotNone(order.payment_confirmed_at)
        self.assertEqual(order.lines.get().quantity, 2)
        self.assertEqual(order.packages.get().quantity, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(self.client.get(reverse("shop:payment_complete")), order.code)
        self.assertEqual(self.client.session["product_cart"], {str(self.item.pk): 1})
        self.assertEqual(next_step(order), "accept")
        self.assertTrue(advance_order(order, "accept", notify=False))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PROCESSING)

    @override_settings(STRIPE_SECRET_KEY="sk_test_checkout", STRIPE_WEBHOOK_SECRET="whsec_checkout",
                       STRIPE_PUBLIC_BASE_URL="https://shop.example.com")
    @patch("shop.stripe_checkout.stripe.StripeClient")
    def test_expired_card_checkout_releases_reservation_and_preserves_cart(self, sdk):
        draft = self.start_card_checkout(sdk, auto_accept=True)
        self.send_card_event(draft, paid=False)
        self.send_card_event(draft, paid=False)
        self.assertFalse(Order.objects.exists())
        self.item.refresh_from_db()
        self.package.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 3)
        self.assertEqual(self.package.stock_quantity, 5)
        self.assertContains(self.client.get(reverse("shop:payment_incomplete")), "ancora nel carrello")
        self.assertEqual(self.client.session["product_cart"], {str(self.item.pk): 2})
        self.assertNotIn("stripe_checkout", self.client.session)
        self.assertEqual(self.client.get(self.checkout).status_code, 200)

    @override_settings(STRIPE_SECRET_KEY="sk_test_checkout", STRIPE_WEBHOOK_SECRET="whsec_checkout",
                       STRIPE_PUBLIC_BASE_URL="https://shop.example.com")
    @patch("shop.stripe_checkout.stripe.StripeClient")
    def test_reconciler_releases_stale_draft_without_a_remote_session(self, sdk):
        draft = self.start_card_checkout(sdk)
        StripeCheckoutDraft.objects.filter(pk=draft.pk).update(
            stripe_session_id=None, created_at=timezone.now() - timedelta(hours=2),
        )
        sessions = sdk.return_value.v1.checkout.sessions
        sessions.list.return_value.auto_paging_iter.return_value = iter(())
        call_command("reconcile_stripe_checkouts")
        call_command("reconcile_stripe_checkouts")
        sessions.list.assert_called_once()
        self.assertFalse(Order.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 3)
        self.client.get(reverse("shop:cart"))
        self.assertEqual(self.client.session["product_cart"], {str(self.item.pk): 2})

    def test_promotion_expiry_requires_a_fresh_confirmation(self):
        from datetime import timedelta

        now = timezone.now()
        promotion = Promotion.objects.create(
            name="Natale", active=True, value=20, minimum_quantity=2,
            starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=1),
        )
        promotion.products.add(self.item)
        self.assertContains(self.client.get(reverse("shop:cart")), "Natale")
        details = {**self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S"}
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        page = self.client.get(self.shipping)
        self.assertEqual(page.context["discount_amount"], Decimal("4.00"))
        original = next(iter(page.context["quotes"]))
        Promotion.objects.filter(pk=promotion.pk).update(ends_at=now - timedelta(seconds=1))
        changed = self.client.post(self.shipping, {"method": original})
        self.assertContains(changed, "conferma il costo aggiornato")
        self.assertFalse(Order.objects.exists())
        self.assertEqual(changed.context["discount_amount"], Decimal("0.00"))

    def test_referral_coupon_reserves_use_and_keeps_separate_order_amounts(self):
        from datetime import timedelta

        oil = Product.objects.create(
            name="Olio", slug="olio", price=10, vat_rate=4, active=True, available=True,
            stock_quantity=2, shipping_weight_kg=0,
        )
        self.package.prodotti.add(oil)
        self.client.post(oil.get_absolute_url(), {"quantity": 1})
        now = timezone.now()
        period = {"starts_at": now - timedelta(days=1), "ends_at": now + timedelta(days=1), "active": True}
        automatic = Promotion.objects.create(name="Natale", value=20, **period)
        referral = Promotion.objects.create(
            name="Passaparola", kind=Promotion.Kind.COUPON, value=25, **period,
        )
        automatic.products.add(self.item, oil)
        Promotion.objects.create(name="Solo olio", value=40, **period).products.add(oil)
        referral.products.add(self.item)
        owner = ReferralCustomer.objects.create(name="Cliente offline", phone="123456")
        coupon = Coupon.objects.create(promotion=referral, code="AMICO", owner=owner, max_uses=1)
        details = {**self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S"}
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        self.assertRedirects(self.client.post(self.shipping, {"coupon_action": "apply", "coupon_code": "amico"}), self.shipping)
        service = self.rate.servizio
        service.prodotti_ammessi.set([self.item])
        without_rate = self.client.get(self.shipping)
        self.assertEqual(without_rate.context["discount_amount"], Decimal("10.00"))
        self.assertFalse(without_rate.context["quotes"])

        service.prodotti_ammessi.add(oil)
        page = self.client.get(self.shipping)
        self.assertEqual(page.context["discount_amount"], Decimal("10.00"))
        self.assertRedirects(self.client.post(self.shipping, {"method": next(iter(page.context["quotes"]))}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal("30.00"))
        self.assertEqual(order.total, order.subtotal + order.shipping_cost - 10)
        self.assertEqual(order.promotion_discounts, [("Natale", Decimal("6.00")), ("Passaparola", Decimal("4.00"))])
        self.assertEqual(order.lines.get(product=self.item).discount_amount, Decimal("8.00"))
        self.assertEqual(order.lines.get(product=oil).discount_amount, Decimal("2.00"))
        self.assertEqual(CouponUse.objects.get().coupon, coupon)
        Product.objects.filter(pk=self.item.pk).update(thumbnail="products/thumbnails/vino.webp")
        Order.objects.filter(pk=order.pk).update(payment_confirmed_at=timezone.now(), packing_cost=Decimal("2.00"))
        summary = self.client.get(reverse("shop:payment_complete"))
        self.assertContains(summary, 'src="/media/products/thumbnails/vino.webp"')
        self.assertContains(summary, "Riepilogo ordine")
        self.assertContains(summary, "Confezioni antishock")
        self.assertContains(summary, "2,00 EUR")
        self.assertContains(summary, "Sconto · Passaparola")
        self.assertContains(summary, "Sconto · Natale")
        self.assertContains(summary, "−6,00 EUR")
        self.assertContains(summary, "−4,00 EUR")
        self.assertContains(summary, f"{order.total:.2f}".replace(".", ",") + " EUR")
        self.assertFalse(coupon.available_to(self.client.get(self.payment).wsgi_request.user))
        Order.objects.filter(pk=order.pk).update(status=Order.Status.CANCELLED)
        guest = self.client.get(reverse("shop:cart")).wsgi_request.user
        self.assertTrue(coupon.available_to(guest))
        owner.account = get_user_model().objects.create_user("referrer")
        owner.save()
        self.assertFalse(Coupon.objects.get(pk=coupon.pk).available_to(owner.account))

    def test_required_shipping_error_is_rendered_in_the_same_field_container(self):
        response = self.client.post(self.checkout, {
            **self.address, "shipping_first_name": "",
            "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        })
        self.assertIn("shipping_first_name", response.context["form"].errors)
        fields = response.content.decode().split('<div class="shipping-address-field">')
        first_name = next(field.split("</div>", 1)[0] for field in fields[1:] if 'for="id_shipping_first_name"' in field)
        self.assertIn('id="id_shipping_first_name_error"', first_name)
        self.assertIn("Questo campo è obbligatorio.", first_name)

    def test_italian_postal_code_lookup_and_checkout_validation(self):
        ItalianLocality.objects.create(postal_code="85022", city="Altra località", province="Potenza")
        lookup = reverse("accounts:postal_code_localities", args=["85022"])
        self.assertEqual(self.client.get(lookup).json(), {"localities": [
            {"city": "Altra località", "province": "Potenza"}, {"city": "Barile", "province": "Potenza"},
        ]})
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }
        details.pop("shipping_address_line_2")
        details.pop("billing_address_line_2")
        invalid = self.client.post(self.checkout, {**details, "billing_tax_id": "RSSMRA85T10A562A"})
        self.assertIn("billing_tax_id", invalid.context["form"].errors)
        self.assertRedirects(self.client.post(self.checkout, {**details, "separate_billing": "on"}), self.shipping)
        review = self.client.get(self.shipping).context["shipping"]
        self.assertEqual(review["shipping_address_line_2"], "")
        self.assertEqual(review["billing_address_line_2"], "")
        response = self.client.post(self.checkout, {**details, "shipping_city": "Località inesistente"})
        self.assertIn("shipping_city", response.context["form"].errors)
        self.assertRedirects(self.client.post(self.checkout, {**details, "shipping_region": "Errata"}), self.shipping)
        review = self.client.get(self.shipping).context["shipping"]
        self.assertEqual(review["shipping_region"], "Potenza")
        self.assertEqual(review["billing_region"], "Potenza")

    def test_fiscal_codes_follow_billing_country_at_checkout(self):
        for customer_type, billing_details, code in (
            ("private", {"billing_first_name": "Mario", "billing_last_name": "Rossi"}, "billing_tax_id"),
            ("business", {"billing_company_name": "Azienda", "billing_vat_number": "DK123"}, "billing_recipient_code"),
        ):
            with self.subTest(customer_type=customer_type):
                details = {**self.address, **billing_details, "customer_type": customer_type}
                response = self.client.post(self.checkout, {**details, "billing_country": "DK"})
                self.assertIn(code, response.context["form"].errors)
                self.assertRedirects(self.client.post(self.checkout, {
                    **details, "separate_billing": "on", "billing_country": "DK",
                    "billing_city": "Copenaghen", "billing_postal_code": "1050", "billing_region": "Hovedstaden",
                }), self.shipping)
                review = self.client.get(self.shipping).context["shipping"]
                self.assertEqual(review["billing_country"], "DK")
                self.assertEqual(review[code], "")

    @override_settings(FORCED_LOCATION="IT")
    def test_shipping_country_reprices_cart_and_requires_review(self):
        domestic = FasciaPrezzo.objects.create(nome="Italia")
        foreign = FasciaPrezzo.objects.create(nome="Danimarca")
        PaeseFasciaPrezzo.objects.create(paese="IT", fascia=domestic)
        PaeseFasciaPrezzo.objects.create(paese="DK", fascia=foreign)
        PrezzoProdotto.objects.create(prodotto=self.item, fascia=domestic, importo=10)
        PrezzoProdotto.objects.create(prodotto=self.item, fascia=foreign, importo=Decimal("12.50"))
        PaeseZonaSpedizione.objects.create(paese="DK", zona=self.rate.zona)
        details = {
            **self.address, "shipping_country": "DK", "shipping_city": "Copenaghen",
            "shipping_postal_code": "1050", "shipping_region": "Hovedstaden", "separate_billing": "on",
            "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }

        self.assertRedirects(self.client.post(self.checkout, details), self.shipping, fetch_redirect_response=False)
        cart = reverse("shop:cart")
        self.assertRedirects(self.client.get(self.shipping), cart, fetch_redirect_response=False)
        self.assertFalse(Order.objects.exists())
        review = self.client.get(cart)
        self.assertContains(review, "Il prezzo di questo prodotto è cambiato.")
        self.assertEqual(review.context["subtotal"], Decimal("25.00"))
        self.assertEqual(self.client.session["cart_prices"][str(self.item.pk)], "12.50")
        self.assertContains(self.client.get(self.item.get_absolute_url()), "12,50")
        shipping = self.client.get(self.shipping)
        self.assertContains(shipping, "12,50")
        method = next(iter(shipping.context["quotes"]))
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.billing_country, "IT")
        self.assertEqual(order.subtotal, Decimal("25.00"))
        self.assertEqual(order.lines.get().unit_price, Decimal("12.50"))
        self.assertEqual(order.total, Decimal("32.00"))

    def test_guest_order_snapshots_addresses_items_and_shipping(self):
        url = self.checkout + "?customer_type=private"
        self.assertIn("billing_tax_id", self.client.post(url, self.address).context["form"].errors)
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi",
            "billing_tax_id": "RSSMRA85T10A562S", "billing_company_name": "Ignorata",
        }
        self.assertRedirects(self.client.post(url, details), self.shipping)
        self.assertContains(self.client.get(self.checkout), 'value="Via Roma 25"')
        shipping = self.client.get(self.shipping)
        self.assertContains(shipping, "7,00")
        self.assertNotContains(shipping, "5,00")
        method = next(iter(shipping.context["quotes"]))
        TariffaSpedizione.objects.filter(pk=self.rate.pk).update(formula_importo="8")
        self.assertContains(self.client.post(self.shipping, {"method": method}), "conferma il costo aggiornato")
        self.assertFalse(Order.objects.exists())
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        self.assertRedirects(self.client.post(self.shipping, {
            "method": method, "shipping_notes": "Suonare al secondo piano",
        }), self.payment)
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 1)
        self.assertNotIn("product_cart", self.client.session)
        order = Order.objects.get()
        self.assertIsNone(order.user_id)
        self.assertEqual(order.shipping_address_line_1, "Via Roma 25")
        self.assertEqual(order.billing_address_line_1, order.shipping_address_line_1)
        self.assertEqual(order.phone, "+39 0123 456789")
        self.assertEqual(order.billing_company_name, "")
        self.assertEqual(order.shipping_cost, Decimal("8.00"))
        self.assertEqual(order.shipping_notes, "Suonare al secondo piano")
        self.assertEqual(order.lines.get().unit_price, Decimal("10.00"))
        self.assertContains(self.client.get(self.payment), "28,00")
        self.assertRedirects(Client().get(self.payment), self.checkout, fetch_redirect_response=False)

    def test_required_checkout_contacts_and_alternative_billing_validation(self):
        details = {
            **self.address, "customer_type": "private",
            "billing_first_name": "Anna", "billing_last_name": "Verdi", "billing_tax_id": "RSSMRA85T10A562S",
            "billing_company_name": "Da ignorare", "billing_address_line_1": "Da ignorare",
        }
        no_phone = self.client.post(self.checkout, {**details, "email": self.address["email"], "phone": ""})
        self.assertIn("phone", no_phone.context["form"].errors)
        no_email = self.client.post(self.checkout, {**details, "email": ""})
        self.assertIn("email", no_email.context["form"].errors)
        separate = self.client.post(self.checkout, {
            **details, "separate_billing": "on", "billing_country": "DK",
            "billing_city": "Copenaghen", "billing_postal_code": "1050", "billing_region": "",
        })
        self.assertIn("billing_region", separate.context["form"].errors)
        missing_recipient = self.client.post(self.checkout, {
            **details, "customer_type": "business", "billing_vat_number": "IT123",
        })
        self.assertIn("billing_recipient_code", missing_recipient.context["form"].errors)

        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.email, self.address["email"])
        self.assertEqual(order.phone, details["phone"])
        self.assertEqual((order.billing_first_name, order.billing_last_name), ("Anna", "Verdi"))
        self.assertEqual(order.billing_address_line_1, order.shipping_address_line_1)
        self.assertEqual(order.billing_company_name, "")

    def test_stock_change_rolls_back_the_whole_order(self):
        other_item = Product.objects.create(
            name="Olio", slug="olio", price=10, active=True, available=True, stock_quantity=1,
            shipping_weight_kg=0,
        )
        self.package.prodotti.add(other_item)
        self.client.post(other_item.get_absolute_url(), {"quantity": 1})
        url = self.checkout + "?customer_type=business"
        details = {**self.address, "billing_company_name": "Azienda SRL", "billing_vat_number": "IT123", "billing_recipient_code": "ABC1234"}
        self.assertRedirects(self.client.post(url, details), self.shipping)
        method = next(iter(self.client.get(self.shipping).context["quotes"]))

        def read_settings_after_other_checkout():
            Product.objects.filter(pk=other_item.pk).update(stock_quantity=0)
            return OrderSettings()

        with patch.object(OrderSettings, "current", side_effect=read_settings_after_other_checkout):
            response = self.client.post(self.shipping, {"method": method}, follow=True)

        self.assertRedirects(response, reverse("shop:cart"))
        self.assertContains(response, "Prezzo o disponibilità aggiornati.")
        self.assertFalse(Order.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 3)

    def test_business_fields_and_account_association(self):
        user = get_user_model().objects.create_user("azienda")
        self.client.force_login(user)
        url = self.checkout + "?customer_type=business"
        page = self.client.get(url)
        self.assertContains(page, 'name="billing_vat_number"')
        self.assertEqual(page.context["form"]["customer_type"].value(), "business")
        details = {**self.address, "billing_company_name": "Azienda SRL", "billing_vat_number": "IT123", "billing_recipient_code": "ABC1234"}
        self.assertRedirects(self.client.post(url, details), self.shipping)
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.user, user)
        self.assertEqual(order.billing_company_name, "Azienda SRL")
        self.assertEqual(order.billing_first_name, "")

    def test_zero_weight_uses_lowest_weight_band_without_a_flat_rate(self):
        Product.objects.filter(pk=self.item.pk).update(shipping_weight_kg=0)
        url = self.checkout + "?customer_type=business"
        details = {**self.address, "billing_company_name": "Azienda SRL", "billing_vat_number": "IT123", "billing_recipient_code": "ABC1234"}
        self.assertRedirects(self.client.post(url, details), self.shipping)
        quotes = self.client.get(self.shipping).context["quotes"]
        self.assertEqual([rate.amount for rate in quotes.values()], [Decimal("5.00")])
        self.assertRedirects(self.client.post(self.shipping, {"method": next(iter(quotes))}), self.payment)
        self.assertEqual(Order.objects.get().shipping_cost, Decimal("5.00"))

    def test_shipping_combines_strict_limits_and_includes_fuel_surcharge(self):
        self.rate.fino_a_cm3 = Decimal("8001")
        self.rate.pesovolumetrico_max = Decimal("2.000")
        self.rate.pesovolumetrico_min = Decimal("2.000")
        self.rate.formula_importo = "pv + (v / 2000) + p - 0.6"
        service = self.rate.servizio
        service.coefficiente_pesovolumetrico = Decimal("4000")
        service.fuel_surcharge = Decimal("12.50")
        service.save()
        self.rate.save()
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)

        for field, equality_limit in (
            ("fino_a_kg", Decimal("1.600")),
            ("fino_a_cm3", Decimal("8000")),
        ):
            with self.subTest(field=field):
                TariffaSpedizione.objects.filter(pk=self.rate.pk).update(**{field: equality_limit})
                self.assertFalse(self.client.get(self.shipping).context["quotes"])
                TariffaSpedizione.objects.filter(pk=self.rate.pk).update(**{field: getattr(self.rate, field)})

        TariffaSpedizione.objects.filter(pk=self.rate.pk).update(
            pesovolumetrico_min=Decimal("2.001"), pesovolumetrico_max=None,
        )
        self.assertFalse(self.client.get(self.shipping).context["quotes"])
        self.rate.save()

        shipping = self.client.get(self.shipping)
        self.assertContains(shipping, "7,88")

        # La fascia esclude anche i pesi volumetrici sopra il massimo.
        ServizioSpedizione.objects.filter(pk=service.pk).update(coefficiente_pesovolumetrico=3000)
        self.assertFalse(self.client.get(self.shipping).context["quotes"])

        # Senza coefficiente, la formula usa il peso effettivo per pv.
        TariffaSpedizione.objects.filter(pk=self.rate.pk).update(pesovolumetrico_min=None)
        for disabled_coefficient in (None, Decimal("0")):
            ServizioSpedizione.objects.filter(pk=service.pk).update(
                coefficiente_pesovolumetrico=disabled_coefficient,
            )
            shipping = self.client.get(self.shipping)
            self.assertContains(shipping, "7,43")

        method = next(iter(shipping.context["quotes"]))
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        self.assertEqual(Order.objects.get().shipping_cost, Decimal("7.43"))

    def test_product_and_package_weights_require_explicit_values(self):
        for item, field in ((self.item, "shipping_weight_kg"), (self.package, "peso")):
            with self.subTest(field=field):
                model = type(item)
                weight = model._meta.get_field(field)
                self.assertIsNone(getattr(model(), field))
                self.assertTrue(weight.formfield().required)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    model.objects.filter(pk=item.pk).update(**{field: None})

    def test_same_service_uses_different_rates_for_ordinary_and_remote_postcodes(self):
        ordinary = self.rate.zona
        ordinary.cap_esclusi = "85022"
        ordinary.save()
        remote = ZonaSpedizione.objects.create(nome="Italia disagiata", cap_inclusi="85022")
        PaeseZonaSpedizione.objects.create(paese="IT", zona=remote)
        TariffaSpedizione.objects.create(servizio=self.rate.servizio, zona=remote, formula_importo="15")
        worldwide = ZonaSpedizione.objects.create(nome="Internazionale", cap_esclusi="10115")
        worldwide_country = PaeseZonaSpedizione(paese="ZZ", zona=worldwide)
        worldwide_country.full_clean()
        worldwide_country.save()
        self.assertIn(("ZZ", "Tutti i paesi"), PaeseZonaSpedizione._meta.get_field("paese").formfield().choices)
        TariffaSpedizione.objects.create(servizio=self.rate.servizio, zona=worldwide, formula_importo="25")
        ItalianLocality.objects.create(postal_code="85023", city="Barile", province="Potenza")
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }

        for postcode, amount in (("85022", Decimal("15.00")), ("85023", Decimal("7.00"))):
            with self.subTest(postcode=postcode):
                data = {**details, "shipping_postal_code": postcode}
                self.assertRedirects(self.client.post(self.checkout, data), self.shipping)
                quotes = self.client.get(self.shipping).context["quotes"]
                self.assertEqual([quote.amount for quote in quotes.values()], [amount])

        for postcode, expected in (("10117", [Decimal("25.00")]), ("10115", [])):
            with self.subTest(postcode=postcode):
                data = {
                    **details, "shipping_country": "DE", "shipping_city": "Berlin",
                    "shipping_region": "Berlin", "shipping_postal_code": postcode, "billing_tax_id": "",
                }
                self.assertRedirects(self.client.post(self.checkout, data), self.shipping)
                quotes = self.client.get(self.shipping).context["quotes"]
                self.assertEqual([quote.amount for quote in quotes.values()], expected)

    def test_checkout_offers_only_services_accepting_every_product(self):
        oil = Product.objects.create(
            name="Olio", slug="olio", price=10, active=True, available=True,
            stock_quantity=2, shipping_weight_kg=0,
        )
        self.package.prodotti.add(oil)
        self.client.post(oil.get_absolute_url(), {"quantity": 1})
        restricted = self.rate.servizio
        restricted.prodotti_ammessi.set([self.item])

        unrestricted = ServizioSpedizione.objects.create(corriere="Libero", nome="Standard", attivo=True)
        allowed = ServizioSpedizione.objects.create(corriere="Compatibile", nome="Standard", attivo=True)
        allowed.prodotti_ammessi.set([self.item, oil])
        for service in (unrestricted, allowed):
            TariffaSpedizione.objects.create(servizio=service, zona=self.rate.zona, formula_importo="9")

        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        page = self.client.get(self.shipping)
        quotes = {rate.service.pk: key for key, rate in page.context["quotes"].items()}
        self.assertEqual(set(quotes), {unrestricted.pk, allowed.pk})

        allowed.prodotti_ammessi.remove(oil)
        response = self.client.post(self.shipping, {"method": quotes[allowed.pk]})
        self.assertIn("method", response.context["form"].errors)
        self.assertFalse(Order.objects.exists())
        self.assertRedirects(self.client.post(self.shipping, {"method": quotes[unrestricted.pk]}), self.payment)

    @override_settings(ECOPARCEL_SHIPPER_DETAILS=(
        '{"country":"IT","contact_name":"Mittente","address":"Via Roma 1","city":"Barile",'
        '"postcode":"85022","phone":"+390123456789","email_address":"shop@example.com"}'
    ))
    @patch("product_packaging.ecoparcel.draft_authorization", return_value="Bearer test")
    @patch("product_packaging.ecoparcel.benchmark_request")
    def test_ecoparcel_checkout_uses_live_quote_and_revalidates_price(self, options, authorization):
        self.package.capacita = 1
        self.package.save()
        service = self.rate.servizio
        service.ecoparcel_live_rates = True
        service.fuel_surcharge = 20
        service.permette_contrassegno = True
        service.save()
        service.prodotti_ammessi.set([self.item])
        TariffaSpedizione.objects.filter(servizio=service).delete()
        PaeseZonaSpedizione.objects.filter(paese="IT").delete()
        fallback = ServizioSpedizione.objects.create(corriere="Manuale", nome="Standard", attivo=True)
        TariffaSpedizione.objects.create(servizio=fallback, zona=self.rate.zona, formula_importo="9")
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }

        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        remote = {"id": "ABC123", "status": "TEMP", "paid": False, "total_price": "12.20"}
        options.return_value = {"orders": [remote]}
        options.reset_mock()
        self.assertFalse(self.client.get(self.shipping).context["quotes"])
        options.assert_not_called()
        PaeseZonaSpedizione.objects.create(paese="IT", zona=self.rate.zona)
        options.reset_mock()
        outside_zone = ZonaSpedizione.objects.create(nome="Estero")
        PaeseZonaSpedizione.objects.create(paese="DE", zona=outside_zone)
        live_rate = TariffaSpedizione.objects.create(servizio=service, zona=outside_zone)
        covered = self.client.get(self.shipping)
        self.assertEqual([rate.service.pk for rate in covered.context["quotes"].values()], [fallback.pk])
        options.assert_not_called()

        live_rate.zona = self.rate.zona
        live_rate.save(update_fields=["zona"])
        session = self.client.session
        draft = session["checkout_draft"]
        draft["details"]["email"] = ""
        session["checkout_draft"] = draft
        session.save()
        self.assertRedirects(self.client.get(self.shipping), self.checkout)
        options.assert_not_called()
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)

        shell = self.client.get(self.shipping)
        self.assertContains(shell, "Caricamento dei preventivi di spedizione")
        options.assert_not_called()
        page = self.client.get(self.shipping, {"preventivi": "1"})
        method = next(key for key, rate in page.context["quotes"].items() if rate.service.pk == service.pk)
        self.assertEqual({rate.service.pk for rate in page.context["quotes"].values()}, {service.pk, fallback.pk})
        home_request, locker_request, points_request = options.call_args_list
        self.assertEqual(home_request.args, ("POST", "/api/order/", "Bearer test"))
        self.assertEqual(locker_request.kwargs["body"]["orders"][0]["transportation_type"], "locker_to_locker")
        self.assertIn("for_consignee=true", points_request.args[1])
        payload = home_request.kwargs["body"]
        self.assertIs(payload["confirm_and_pay"], False)
        data = payload["orders"][0]
        self.assertEqual(data["transportation_type"], "locker_to_door")
        self.assertEqual(data["consignee_details"]["postcode"], "85022")
        self.assertEqual([box["weight"] for box in data["parcels"]], ["1.00", "1.00"])
        self.assertEqual([box["value"] for box in data["parcels"]], ["10.00", "10.00"])
        options.reset_mock()
        self.client.get(self.shipping, {"preventivi": "1"})
        options.assert_called_once()
        self.assertEqual(options.call_args.args[0], "GET")
        options.side_effect = EcoparcelError("Timeout")
        fallback_page = self.client.post(self.shipping, {"method": method})
        self.assertEqual([rate.service.pk for rate in fallback_page.context["quotes"].values()], [fallback.pk])
        service.prodotti_ammessi.clear()
        options.reset_mock()
        self.assertNotContains(self.client.get(self.shipping), str(service))
        options.assert_not_called()
        service.prodotti_ammessi.set([self.item])
        options.side_effect = None
        self.assertEqual(page.context["quote_details"][method]["carrier_cost"], Decimal("12.20"))
        self.assertEqual(page.context["quote_details"][method]["payments"], [])

        options.return_value = {**remote, "total_price": "13.42"}
        changed = self.client.post(self.shipping, {"method": method})
        change_request = next(call for call in options.call_args_list if call.args[:2] == ("PUT", "/api/order/ABC123/"))
        self.assertIs(change_request.kwargs["body"]["confirm_and_pay"], False)
        self.assertIn("method", changed.context["form"].errors)
        self.assertFalse(Order.objects.exists())
        method = next(key for key, rate in changed.context["quotes"].items() if rate.service.pk == service.pk)
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.shipping_cost, Decimal("13.42"))
        self.assertTrue(order.ecoparceldraft.retained)

        staff = get_user_model().objects.create_superuser("super", "admin@example.com", "test-password")
        self.client.force_login(staff)
        admin_page = self.client.get(reverse("admin:shop_order_change", args=[order.pk]))
        self.assertContains(admin_page, "Bozza Ecoparcel ABC123")
        self.assertNotContains(admin_page, "Seleziona punto di deposito")
        with self.assertRaises(NoReverseMatch):
            reverse("admin:shop_order_ecoparcel_deposit", args=[order.pk])

    @override_settings(ECOPARCEL_SHIPPER_DETAILS=(
        '{"country":"IT","contact_name":"Mittente","address":"Via Roma 1","city":"Barile",'
        '"postcode":"85022","phone":"+390123456789","email_address":"shop@example.com"}'
    ))
    @patch("product_packaging.ecoparcel.draft_authorization", return_value="Bearer test")
    @patch("product_packaging.ecoparcel.benchmark_request")
    def test_ecoparcel_locker_requires_compatible_point_and_reconfirms_price(self, api, authorization):
        service = self.rate.servizio
        service.ecoparcel_live_rates = True
        service.save()
        service.prodotti_ammessi.add(self.item)
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi",
            "billing_tax_id": "RSSMRA85T10A562S",
        }
        point = {"id": "42", "name": "Locker Barile", "latitude": "40.94", "longitude": "15.67"}
        update_count = 0

        def ecoparcel(method, path, authorization, *, expected, body=None):
            nonlocal update_count
            if method == "POST":
                self.assertIs(body["confirm_and_pay"], False)
                mode = body["orders"][0]["transportation_type"]
                self.assertIn(mode, ("locker_to_door", "locker_to_locker"))
                return {"orders": [{
                    "id": "LOCK42" if mode == "locker_to_locker" else "HOME01",
                    "status": "TEMP", "paid": False, "total_price": "10.00",
                    "warnings": ["Select a delivery point."] if mode == "locker_to_locker" else [],
                }]}
            if method == "GET":
                self.assertIn("order_id=LOCK42", path)
                return [{"pudo_points": []}, {"pudo_points": [{**point, "id": 42}]}]
            if method == "DELETE":
                self.assertEqual(path, "/api/order/HOME01/")
                return None
            self.assertEqual(path, "/api/order/LOCK42/")
            self.assertEqual(body, {"consignee_details": {"pudo_point": "42"}, "confirm_and_pay": False})
            update_count += 1
            return {"id": "LOCK42", "status": "TEMP", "paid": False, "total_price": "11.00"}

        api.side_effect = ecoparcel
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        page = self.client.get(self.shipping, {"preventivi": "1"})
        self.assertEqual({quote.mode for quote in page.context["quotes"].values()}, {"locker_to_door", "locker_to_locker"})
        locker = next(key for key, quote in page.context["quotes"].items() if quote.points)
        self.assertEqual(page.context["quote_details"][locker]["points"], (point,))
        invalid = self.client.post(self.shipping, {"method": locker, "locker_point": "99"})
        self.assertIn("method", invalid.context["form"].errors)
        self.assertEqual(update_count, 0)
        changed = self.client.post(self.shipping, {"method": locker, "locker_point": "42"})
        self.assertIn("method", changed.context["form"].errors)
        self.assertFalse(Order.objects.exists())
        updated = next(key for key, quote in changed.context["quotes"].items() if quote.points)
        self.assertNotEqual(locker, updated)
        self.assertEqual(changed.context["quote_details"][updated]["delivery_point_id"], "42")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(self.shipping, {"method": updated, "locker_point": "42"}), self.payment)
        self.assertEqual([call.args[:2] for call in api.call_args_list if call.args[0] == "DELETE"], [
            ("DELETE", "/api/order/HOME01/"),
        ])
        self.assertFalse(EcoparcelDraft.objects.filter(remote_id="HOME01").exists())
        order = Order.objects.get()
        self.assertEqual(order.ecoparceldraft.delivery_point, point)
        self.assertEqual(order.shipping_cost, Decimal("11.00"))

    @patch("shop.ecoparcel_drafts.delete_draft")
    def test_manual_shipping_discards_both_drafts_and_cleanup_retries_failures(self, delete):
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi",
            "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        reference = self.client.session["checkout_draft"]["reference"]
        for mode, remote_id in (("locker_to_door", "HOME01"), ("locker_to_locker", "LOCK42")):
            EcoparcelDraft.objects.create(
                checkout_reference=reference, service=self.rate.servizio, transportation_type=mode, remote_id=remote_id,
            )
        old = EcoparcelDraft.objects.create(
            checkout_reference=uuid4(), service=self.rate.servizio, remote_id="OLD001",
        )
        EcoparcelDraft.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(hours=25))
        recent = EcoparcelDraft.objects.create(
            checkout_reference=uuid4(), service=self.rate.servizio, remote_id="NEW001",
        )
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        delete.side_effect = [None, EcoparcelError("Timeout")]
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        self.assertEqual([call.args[0] for call in delete.call_args_list], ["HOME01", "LOCK42"])
        self.assertTrue(EcoparcelDraft.objects.filter(remote_id="LOCK42").exists())

        delete.reset_mock(side_effect=True)
        call_command("cleanup_ecoparcel_drafts", stdout=StringIO())
        self.assertEqual({call.args[0] for call in delete.call_args_list}, {"LOCK42", "OLD001"})
        self.assertEqual(list(EcoparcelDraft.objects.values_list("pk", flat=True)), [recent.pk])

    def test_fixed_shipping_rate_and_bank_transfer(self):
        owner = get_user_model().objects.create_user(
            "titolare", email=self.address["email"], verified_email=self.address["email"],
        )
        OrderSettings.objects.create(
            bank_transfer_enabled=True, bank_transfer_iban="IT00TEST", bank_transfer_beneficiary="Azienda",
        )
        Product.objects.filter(pk=self.item.pk).update(shipping_weight_kg=Decimal("1.500"))
        TariffaSpedizione.objects.create(servizio=self.rate.servizio, zona=self.rate.zona, formula_importo="9")
        details = {
            **self.address, "shipping_country": "DK", "billing_country": "DK", "separate_billing": "on",
            "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }
        url = self.checkout + "?customer_type=private"
        self.assertRedirects(self.client.post(url, details), self.shipping)
        self.assertContains(self.client.get(self.shipping), "Non ci sono tariffe disponibili")
        self.assertFalse(Order.objects.exists())

        self.assertRedirects(self.client.post(url, {**details, "shipping_country": "IT"}), self.shipping)
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        self.assertContains(self.client.post(self.shipping, {"method": method}), "Questo campo è obbligatorio")
        self.assertRedirects(self.client.post(self.shipping, {
            "method": method, "payment": "bank_transfer",
        }), reverse("shop:payment_complete"))
        self.assertRedirects(self.client.get(self.payment), reverse("shop:payment_complete"))
        response = self.client.get(reverse("shop:payment_complete"))
        order = Order.objects.get()
        self.assertEqual(order.user_id, owner.pk)
        self.assertContains(response, "verrà elaborato alla ricezione del bonifico")
        self.assertContains(response, "IT00TEST")
        self.assertNotContains(response, "Supplemento di pagamento")
        self.assertContains(response, "Azienda")
        self.assertContains(response, order.code)
        self.assertContains(response, f"{order.total:.2f}".replace(".", ",") + " EUR")
        self.assertIsNone(order.payment_confirmed_at)
        self.assertEqual(order.payment_method, "bank_transfer")
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.assertEqual(order.shipping_cost, Decimal("9.00"))
        self.assertEqual(order.total, Decimal("29.00"))


    def test_packaging_vat_is_charged_and_counts_in_shipping_weights(self):
        self.package.costo = Decimal("3.00")
        self.package.costo_riempitivo = Decimal("0.50")
        self.package.vat_rate = Decimal("22.00")
        self.package.save(update_fields=["costo", "costo_riempitivo", "vat_rate"])
        cart = self.client.get(reverse("shop:cart"))
        self.assertEqual(cart.context["packing_cost"], Decimal("6.10"))
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi",
            "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        page = self.client.get(self.shipping)
        method, = page.context["quote_details"]
        self.assertEqual(page.context["quote_details"][method]["carrier_cost"], Decimal("7.31"))
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.packing_cost, Decimal("6.10"))
        self.assertEqual(order.shipping_cost, Decimal("13.41"))
        self.assertEqual(order.packing_vat_breakdown, [
            {"rate": "22.00", "net": "5.00", "vat": "1.10", "gross": "6.10"},
        ])
        self.assertEqual(order.shipping_vat_breakdown, [
            {"rate": "0.00", "net": "5.60", "vat": "0.00", "gross": "5.60"},
            {"rate": "22.00", "net": "1.40", "vat": "0.31", "gross": "1.71"},
        ])
        self.assertEqual(order.packages.get().vat_rate, Decimal("22.00"))
        self.client.force_login(get_user_model().objects.create_superuser("packing-admin"))
        admin_order = self.client.get(reverse("admin:shop_order_change", args=[order.pk]))
        self.assertContains(admin_order, "5,00 EUR netto + 1,10 EUR IVA (22,00%)")

    def test_mixed_shipping_vat_is_rounded_and_archived(self):
        Product.objects.filter(pk=self.item.pk).update(price="36.60", vat_rate=22)
        oil = Product.objects.create(
            name="Olio", slug="olio-iva", price="41.60", vat_rate=4, shipping_weight_kg="0.100",
            active=True, available=True, stock_quantity=3,
        )
        self.package.prodotti.add(oil)
        # Rebuild the cart so its price snapshot reflects the updated wine price.
        self.client = Client()
        self.client.post(self.item.get_absolute_url(), {"quantity": 2})
        self.client.post(oil.get_absolute_url(), {"quantity": 1})
        self.rate.formula_importo = "8.00"
        self.rate.save(update_fields=["formula_importo"])
        self.rate.servizio.fuel_surcharge = Decimal("25.00")
        self.rate.servizio.save(update_fields=["fuel_surcharge"])
        config = OrderSettings.objects.create(round_checkout_costs=False)
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi",
            "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        page = self.client.get(self.shipping)
        old_method, = page.context["quote_details"]
        self.assertEqual(page.context["quote_details"][old_method]["carrier_cost"], Decimal("11.48"))

        config.round_checkout_costs = True
        config.save(update_fields=["round_checkout_costs"])
        changed = self.client.post(self.shipping, {"method": old_method})
        self.assertIn("method", changed.context["form"].errors)
        method, = changed.context["quote_details"]
        self.assertEqual(changed.context["quote_details"][method]["carrier_cost"], Decimal("11.00"))
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.shipping_cost, Decimal("11.00"))
        self.assertEqual(order.shipping_vat_breakdown, [
            {"rate": "4.00", "net": "3.83", "vat": "0.16", "gross": "3.99"},
            {"rate": "22.00", "net": "5.75", "vat": "1.26", "gross": "7.01"},
        ])
        self.assertEqual(set(order.lines.values_list("vat_rate", flat=True)), {Decimal("4"), Decimal("22")})
        self.client.force_login(get_user_model().objects.create_superuser("vat-admin"))
        admin_order = self.client.get(reverse("admin:shop_order_change", args=[order.pk]))
        self.assertContains(admin_order, "3,83 EUR netto + 0,16 EUR IVA (4,00%)")
        self.assertContains(admin_order, "5,75 EUR netto + 1,26 EUR IVA (22,00%)")

    def test_cash_on_delivery_uses_selected_service_and_rounded_costs(self):
        OrderSettings.objects.create(round_checkout_costs=True)
        self.package.costo = Decimal("1.50")
        self.package.save(update_fields=["costo"])
        self.rate.formula_importo = "7.50"
        self.rate.save(update_fields=["formula_importo"])
        service = ServizioSpedizione.objects.create(
            corriere="Corriere", nome="Contrassegno", attivo=True, contrassegno_carta=True, contrassegno_assegno=True,
        )
        TariffaSpedizione.objects.create(servizio=service, zona=self.rate.zona, formula_importo="7.50")
        details = {
            **self.address, "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_tax_id": "RSSMRA85T10A562S",
        }
        self.assertRedirects(self.client.post(self.checkout, details), self.shipping)
        page = self.client.get(self.shipping)
        methods = {rate.service.pk: key for key, rate in page.context["quotes"].items()}
        self.assertEqual(set(page.context["quote_details"][methods[service.pk]]["payments"]), {
            "cash_on_delivery_card", "cash_on_delivery_check",
        })
        incompatible = self.client.post(self.shipping, {
            "method": methods[self.rate.servizio_id], "payment": "cash_on_delivery_check",
        })
        self.assertIn("payment", incompatible.context["form"].errors)
        self.assertFalse(Order.objects.exists())
        confirmation = reverse("shop:payment_complete")
        self.assertRedirects(self.client.post(self.shipping, {
            "method": methods[service.pk], "payment": "cash_on_delivery_card",
        }), confirmation)
        order = Order.objects.get()
        self.assertEqual(order.payment_method, "cash_on_delivery_card")
        self.assertEqual(order.packing_cost, Decimal("2.00"))
        self.assertEqual(order.shipping_cost, Decimal("10.00"))
        self.assertEqual(order.total, Decimal("30.00"))
        self.assertIsNone(order.payment_confirmed_at)
        self.assertContains(self.client.get(confirmation), "30,00 EUR")
        self.assertContains(self.client.get(confirmation), "Contrassegno con carta")
        for step in ("prepare_cash_on_delivery", "ship", "confirm_cash_on_delivery"):
            self.assertEqual(next_step(order), step)
            self.assertTrue(advance_order(order, step, notify=False))
            order.refresh_from_db()
            if step != "confirm_cash_on_delivery":
                self.assertIsNone(order.payment_confirmed_at)
        self.assertEqual(order.status, Order.Status.SHIPPED)
        self.assertIsNotNone(order.payment_confirmed_at)
        self.assertIsNone(next_step(order))


    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_receipt_review_and_admin_transition_notifications(self):
        OrderSettings.objects.create(auto_accept_orders=False)
        NotificationSettings.objects.create(
            store_email="orders@example.com",
            instagram_url="https://www.instagram.com/test-tenute/",
            facebook_url="https://www.facebook.com/test-tenute/",
        )
        url = self.checkout + "?customer_type=business"
        details = {**self.address, "billing_company_name": "Azienda SRL", "billing_vat_number": "IT123", "billing_recipient_code": "ABC1234"}
        self.client.post(url, details)
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        order = Order.objects.get()
        self.assertIsNone(order.accepted_at)
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.assertEqual([email.to for email in mail.outbox], [[order.email], ["orders@example.com"]])
        self.assertIn("revisione", mail.outbox[0].body)
        self.assertIn("2 × Vino", mail.outbox[0].body)
        customer_html = mail.outbox[0].alternatives[0].content
        self.assertIn("Subtotale prodotti", customer_html)
        self.assertIn("Grazie per aver scelto Tenute Carnevale.", customer_html)
        self.assertIn('href="https://www.instagram.com/test-tenute/"', customer_html)
        self.assertIn("https://www.facebook.com/test-tenute/", mail.outbox[0].body)
        self.assertIn("Via Roma 25", mail.outbox[1].body)
        self.assertIn("Metodo di pagamento scelto", mail.outbox[1].alternatives[0].content)
        self.assertIn('role="presentation" align="center"', mail.outbox[1].alternatives[0].content)
        self.assertContains(self.client.get(self.payment), "in attesa di revisione")

        self.client.force_login(get_user_model().objects.create_superuser("staff"))
        change = reverse("admin:shop_order_change", args=[order.pk])
        advance = reverse("admin:shop_order_advance", args=[order.pk])
        page = self.client.get(change)
        self.assertContains(page, "Accetta l’ordine")
        self.assertContains(page, "Riepilogo ordine")
        self.assertContains(page, "In attesa di registrazione")
        self.assertContains(page, "La data di conferma indica quando è stato registrato l’incasso.")
        self.assertContains(page, "le quantità sono già state scalate")
        self.assertContains(page, "Via Roma 25")
        self.assertEqual(self.client.get(advance).status_code, 405)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(advance, {"step": "accept", "delivery": "silent"})
        self.assertEqual(len(mail.outbox), 2)
        order.refresh_from_db()
        self.assertIsNotNone(order.accepted_at)

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(advance, {"step": "confirm_payment", "delivery": "email"})
            self.client.post(advance, {"step": "confirm_payment", "delivery": "email"})
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn("Pagamento confermato", mail.outbox[-1].subject)
        self.assertContains(self.client.get(change), "tracking_number")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(advance, {"step": "ship", "delivery": "email", "tracking_number": "TRACK123"})
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPED)
        self.assertEqual(order.tracking_number, "TRACK123")
        self.assertIn("TRACK123", mail.outbox[-1].body)
        self.assertNotContains(self.client.get(change), "Aggiorna e invia email")


    def test_opt_in_saves_completed_checkout_and_orders_are_private(self):
        user = get_user_model().objects.create_user("account-customer", email="saved@example.com")
        self.client.force_login(user)
        url = self.checkout + "?customer_type=business"
        details = {
            **self.address, "billing_company_name": "Azienda SRL",
            "billing_vat_number": "IT123", "billing_recipient_code": "ABC1234", "save_address": "on",
        }
        self.assertRedirects(self.client.post(url, details), self.shipping)
        self.assertFalse(user.saved_addresses.exists())
        method = next(iter(self.client.get(self.shipping).context["quotes"]))
        self.assertRedirects(self.client.post(self.shipping, {"method": method}), self.payment)
        address = user.saved_addresses.get(is_default=True)
        self.assertEqual(address.shipping_address_line_1, "Via Roma 25")
        order = user.orders.get()
        address.shipping_address_line_1 = "Via Nuova 1"
        address.save()
        self.assertContains(self.client.get(reverse("accounts:orders")), order.code)
        order_url = reverse("accounts:order_detail", args=[order.reference])
        self.assertContains(self.client.get(order_url), "Via Roma 25")
        self.client.post(self.item.get_absolute_url(), {"quantity": 1})
        self.assertContains(self.client.get(self.checkout), 'value="Via Nuova 1"')
        self.client.force_login(get_user_model().objects.create_user("other-customer"))
        self.assertEqual(self.client.get(order_url).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("accounts:resume_payment", args=[order.reference])).status_code, 404,
        )

    def test_packing_mix_is_priced_and_reserved_in_shipping(self):
        other = Product.objects.create(
            name="Rosato", slug="rosato", price=10, active=True, available=True,
            stock_quantity=3, shipping_weight_kg=0,
        )
        self.client.post(other.get_absolute_url(), {"quantity": 3})
        self.package.delete()
        large = make_package(self.item, other, costo=Decimal("3.00"), costo_riempitivo=Decimal("0.50"))
        make_package(self.item, other, capacita=3, costo=Decimal("2.50"))
        cart = self.client.get(reverse("shop:cart"))
        self.assertEqual(cart.context["packing_cost"], Decimal("3.50"))
        url = self.checkout + "?customer_type=business"
        details = {**self.address, "billing_company_name": "Azienda SRL", "billing_vat_number": "IT123", "billing_recipient_code": "ABC1234"}
        self.assertRedirects(self.client.post(url, details), self.shipping)
        shipping = self.client.get(self.shipping)
        self.assertContains(shipping, "Confezioni antishock")
        self.assertContains(shipping, "3,50")
        self.assertContains(shipping, "7,00")
        self.assertContains(shipping, "60,50")
        self.assertRedirects(self.client.post(self.shipping, {
            "method": next(iter(shipping.context["quotes"])),
        }), self.payment)
        order = Order.objects.get()
        self.assertEqual(order.shipping_cost, Decimal("10.50"))
        group = order.packages.get()
        self.assertEqual((group.package, group.quantity, group.empty_slots), (large, 1, 1))
        self.assertEqual(sum(item["quantity"] for item in group.contents), 5)
        large.refresh_from_db()
        self.assertEqual(large.stock_quantity, 4)

        self.client.force_login(get_user_model().objects.create_superuser("packing-admin"))
        self.client.post(reverse("admin:shop_order_cancel", args=[order.pk]), {"delivery": "silent"})
        large.refresh_from_db()
        self.assertEqual(large.stock_quantity, 5)

    def test_checkout_is_blocked_when_a_combination_cannot_be_packed(self):
        product = Product.objects.create(
            name="Olio", slug="olio", price=10, active=True, available=True,
            stock_quantity=2, shipping_weight_kg=0,
        )
        self.client.post(product.get_absolute_url(), {"quantity": 1})
        cart = reverse("shop:cart")
        response = self.client.get(cart)
        self.assertContains(response, "non disponiamo di confezioni sufficienti")
        self.assertContains(response, 'href="tel:+393472951853"')
        self.assertNotContains(response, "Procedi all’acquisto")
        self.assertRedirects(self.client.get(self.checkout), cart)
