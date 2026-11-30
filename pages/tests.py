from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from shop.models import Product


class SiteLanguageTests(TestCase):
    fixtures = ("prodotti_woocommerce", "articoli_wordpress")

    def setUp(self):
        self.addCleanup(translation.activate, translation.get_language())

    def test_selector_preserves_the_page_and_query(self):
        url = reverse("set_language")
        response = self.client.post(url, {"language": "en", "next": "/shop/?q=vino"})
        self.assertRedirects(response, "/en/shop/?q=vino")
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")
        self.assertContains(self.client.get("/shop/"), "Cerca prodotti")
        self.assertContains(self.client.get("/en/shop/"), "Search products")

    def test_article_fallback_and_product_translation(self):
        product = Product.objects.get(slug="eos")
        self.assertContains(self.client.get("/en/" + product.get_absolute_url().lstrip("/")), product.name_it)
        self.assertContains(self.client.get("/en/cantinando-barile/"), "Cantinando Wine&amp;Art")
        product.name_en = "Eos – The Light of Dawn"
        product.save()
        self.assertContains(self.client.get("/en/prodotto/eos/"), product.name_en)
        self.assertNotContains(self.client.get("/prodotto/eos/"), product.name_en)
        self.assertContains(self.client.get("/en/olio-extravergine-oliva-don-felice/"), "100% organic")
        self.assertContains(self.client.get("/en/olio-extravergine-oliva-don-felice-2/"), 'href="/en/aglianico-del-vulture/"')
