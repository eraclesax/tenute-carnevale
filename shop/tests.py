from decimal import Decimal

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse

from .models import Category, FasciaPrezzo, PrezzoProdotto, Product, Recensione


class CartTests(TestCase):
    def test_checkout_uses_current_catalog_and_cart_can_be_edited(self):
        category = Category.objects.create(name="Vini", slug="vini")
        product = Product.objects.create(
            name="Vino", slug="vino", active=True,
            available=True, stock_quantity=10, sku="VINO", price=Decimal("12.50"),
        )
        product.categories.add(category)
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
    def test_guest_can_review_shipping_data_and_return_to_edit(self):
        item = Product.objects.create(name="Vino", slug="vino", price=10, active=True, available=True, stock_quantity=3)
        self.client.post(item.get_absolute_url(), {"quantity": 2})
        url = reverse("shop:checkout")
        invalid = self.client.post(url, {"country": "XX"})
        self.assertContains(invalid, "Controlla i dati di spedizione")
        data = {
            "recipient": "Mario Rossi", "email": "mario@example.com", "street": "Via Roma 25",
            "city": "Barile", "postal_code": "85022", "country": "IT",
        }
        review = self.client.post(url, data)
        self.assertTemplateUsed(review, "shop/checkout_review.html")
        self.assertContains(review, "Via Roma 25")
        self.assertContains(review, "Italia")
        self.assertContains(review, "20,00")
        edited = self.client.post(url, {**data, "action": "edit"})
        self.assertTemplateUsed(edited, "shop/checkout.html")
        self.assertContains(edited, 'value="Via Roma 25"')

        Product.objects.filter(pk=item.pk).update(price=12)
        response = self.client.post(url, data, follow=True)
        self.assertRedirects(response, reverse("shop:cart"))
        self.assertContains(response, "Rivedi il carrello prima di continuare.")
        self.assertNotContains(response, data["email"])
