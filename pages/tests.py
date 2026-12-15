import json
import re
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from blog.models import Post

from mail.models import Mail, NotificationSettings
from shop.models import FasciaPrezzo, PrezzoProdotto, Product

from .models import Certificate, RobotsSettings


@override_settings(FULL_URL="https://shop.example.com/")
class IndexingTests(TestCase):
    @override_settings(DEBUG=False, ALLOWED_HOSTS=["www.tenute-carnevale.it"])
    def test_google_verification_file_is_served_at_the_root(self):
        response = self.client.get(
            "/googled9718d6064345d5f.html", secure=True, HTTP_HOST="www.tenute-carnevale.it",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/html")
        self.assertEqual(b"".join(response.streaming_content), b"google-site-verification: googled9718d6064345d5f.html\n")

    def test_sitemap_lists_public_objects_in_each_language(self):
        Product.objects.create(name="Vino", slug="vino", price=10, shipping_weight_kg=0, active=True)
        Product.objects.create(name="Olio", slug="olio", price=10, shipping_weight_kg=0, active=False)
        Post.objects.create(title="Visita", slug="visita", published_at=timezone.now())
        Post.objects.create(title="Bozza", slug="bozza")
        response = self.client.get("/sitemap.xml")
        self.assertContains(response, "<loc>https://shop.example.com/chi-siamo/</loc>")
        self.assertContains(response, "<loc>https://shop.example.com/de/prodotto/vino/</loc>")
        self.assertContains(response, "<loc>https://shop.example.com/da/blog/visita/</loc>")
        for path in ("/prodotto/olio/", "/bozza/", "shop.example.com/da/visita/", "/pagamento/", "/mio-account/", "/cerca/"):
            self.assertNotContains(response, path)
        self.assertContains(self.client.get("/robots.txt"), "Sitemap: https://shop.example.com/sitemap.xml")

    def test_robots_rules_follow_the_admin_list(self):
        for bot in ("Baiduspider", "AhrefsBot", "MJ12bot", "BLEXBot", "DotBot", "SemrushBot", "YandexBot"):
            self.assertContains(self.client.get("/robots.txt"), f"User-agent: {bot}\nDisallow: /\n")

        config, _ = RobotsSettings.objects.get_or_create()
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        url = reverse("admin:pages_robotssettings_change", args=[config.pk])
        invalid = self.client.post(url, {"blocked_bots": "*"})
        self.assertIn("blocked_bots", invalid.context["adminform"].form.errors)

        self.assertEqual(self.client.post(url, {"blocked_bots": "ExampleBot\nexamplebot"}).status_code, 302)
        robots = self.client.get("/robots.txt")
        self.assertContains(robots, "User-agent: ExampleBot\nDisallow: /\n", count=1)
        self.assertNotContains(robots, "AhrefsBot")
        self.assertContains(robots, "Disallow: /admin/")
        self.assertContains(robots, "Sitemap: https://shop.example.com/sitemap.xml")

        self.assertEqual(self.client.post(url, {"blocked_bots": ""}).status_code, 302)
        self.assertNotContains(self.client.get("/robots.txt"), "ExampleBot")

    def test_canonical_and_alternates_and_private_pages(self):
        Post.objects.create(title="Visita", slug="visita", published_at=timezone.now())
        page = self.client.get("/en/blog/visita/?ref=newsletter")
        self.assertContains(page, 'rel="canonical" href="https://shop.example.com/en/blog/visita/"')
        self.assertContains(page, 'hreflang="it" href="https://shop.example.com/blog/visita/"')
        self.assertContains(page, 'hreflang="x-default" href="https://shop.example.com/blog/visita/"')
        for path in ("/carrello/", "/en/cerca/", reverse("accounts:login")):
            page = self.client.get(path)
            self.assertContains(page, 'name="robots" content="noindex"')
            self.assertNotContains(page, 'rel="canonical"')


    def test_product_schema_follows_catalog_and_omits_variable_price(self):
        product = Product.objects.create(
            name="Vino </script>", slug="vino", description="<p>Vino del Vulture</p>",
            thumbnail="products/thumbnails/test.png", price="15.00", shipping_weight_kg=0,
            active=True, available=True, stock_quantity=3,
        )

        def render_schema():
            response = self.client.get(product.get_absolute_url())
            match = re.search(rb'<script type="application/ld\+json">(.*?)</script>', response.content)
            self.assertIsNotNone(match)
            return response, json.loads(match.group(1))["@graph"]

        page, (trail, structured_product) = render_schema()
        self.assertNotContains(page, 'class="page-breadcrumbs"')
        self.assertContains(page, '<meta name="description" content="Vino del Vulture">')
        self.assertEqual([item["name"] for item in trail["itemListElement"]], ["Home", "Shop", product.name])
        self.assertEqual(structured_product["image"], ["https://shop.example.com/media/products/thumbnails/test.png"])
        self.assertEqual(structured_product["offers"]["price"], "15.00")
        self.assertEqual(structured_product["offers"]["priceCurrency"], "EUR")
        self.assertEqual(structured_product["offers"]["availability"], "https://schema.org/InStock")

        tier = FasciaPrezzo.objects.create(nome="Estero")
        PrezzoProdotto.objects.create(prodotto=product, fascia=tier, importo="17.00")
        _, (_, structured_product) = render_schema()
        self.assertNotIn("price", structured_product["offers"])

        Product.objects.filter(pk=product.pk).update(stock_quantity=0)
        _, (_, structured_product) = render_schema()
        self.assertEqual(structured_product["offers"]["availability"], "https://schema.org/OutOfStock")


    def test_seo_fields_override_defaults_in_their_own_language(self):
        product = Product.objects.create(
            name_it="Vino", name_en="Wine", slug="vino", price=10, shipping_weight_kg=0, active=True,
            description_en="<p>From the Vulture region</p>",
            seo_title_it="Vino del Vulture", seo_description_it="Descrizione del vino",
        )
        post = Post.objects.create(
            title_it="Visita", title_en="Visit", slug="visita", published_at=timezone.now(),
            excerpt_en="<p>Visit our winery</p>",
            seo_title_it="Visita la cantina", seo_description_it="Descrizione della visita",
        )

        for item, name, title, description, en_name, en_description in (
            (product, "Vino", "Vino del Vulture", "Descrizione del vino", "Wine", "From the Vulture region"),
            (post, "Visita", "Visita la cantina", "Descrizione della visita", "Visit", "Visit our winery"),
        ):
            with self.subTest(item=item):
                with translation.override("it"):
                    path = item.get_absolute_url()
                response = self.client.get(path)
                self.assertContains(response, f"<title>{title} | Tenute Carnevale</title>")
                self.assertContains(response, f'<meta name="description" content="{description}">')
                self.assertContains(response, f"<h1>{name}</h1>")
                response = self.client.get("/en" + path)
                self.assertContains(response, f"<title>{en_name} | Tenute Carnevale</title>")
                self.assertContains(response, f'<meta name="description" content="{en_description}">')


class SiteLanguageTests(TestCase):
    fixtures = ("prodotti_woocommerce", "articoli_wordpress")

    def setUp(self):
        self.addCleanup(translation.activate, translation.get_language())

    def test_selector_preserves_the_page_and_query(self):
        url = reverse("set_language")
        response = self.client.post(url, {"language": "en", "next": "/shop/?q=vino"})
        self.assertRedirects(response, "/en/shop/?q=vino")
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")
        self.assertContains(self.client.get("/shop/"), "Cerca nel sito")
        self.assertContains(self.client.get("/en/shop/"), "Search the site")

    def test_search_results_survive_a_language_change(self):
        product = Product.objects.get(slug="eos")
        product.name_it = "Luce dell’alba"
        product.name_en = "Light of dawn"
        product.save()
        response = self.client.post(reverse("set_language"), {
            "language": "en", "next": "/shop/?q=Luce+dell%E2%80%99alba&page=2",
        }, follow=True)
        self.assertEqual(response.redirect_chain, [("/en/shop/?q=Luce+dell%E2%80%99alba&page=2", 302)])
        self.assertContains(response, "Light of dawn")

    def test_article_fallback_and_product_translation(self):
        product = Product.objects.get(slug="eos")
        self.assertContains(self.client.get("/en/" + product.get_absolute_url().lstrip("/")), product.name_it)
        self.assertContains(self.client.get("/en/blog/cantinando-barile/"), "Cantinando Wine&amp;Art")
        product.name_en = "Eos – The Light of Dawn"
        product.save()
        self.assertContains(self.client.get("/en/prodotto/eos/"), product.name_en)
        self.assertNotContains(self.client.get("/prodotto/eos/"), product.name_en)
        self.assertContains(self.client.get("/en/olio-extravergine-oliva-don-felice/"), "100% organic")
        self.assertContains(self.client.get("/en/chi-siamo/"), 'href="/en/aglianico-del-vulture/"')

    def test_danish_and_german_site_and_editorial_translations(self):
        for code, search, headline in (
            ("da", "Søg på hjemmesiden", "ANDREA CARNEVALES LANDBRUG"),
            ("de", "Website durchsuchen", "LANDWIRTSCHAFTSBETRIEB ANDREA CARNEVALE"),
        ):
            with self.subTest(language=code):
                response = self.client.post(reverse("set_language"), {
                    "language": code, "next": "/en/shop/?q=eos",
                })
                self.assertRedirects(response, f"/{code}/shop/?q=eos")
                self.assertContains(self.client.get(f"/{code}/shop/"), search)
                self.assertContains(self.client.get(f"/{code}/"), headline)
                self.assertContains(
                    self.client.get(f"/{code}/chi-siamo/"),
                    f'href="/{code}/aglianico-del-vulture/"',
                )

    def test_admin_loads_the_language_selector_and_localized_inline_fields(self):
        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_superuser("staff"))
        product = Product.objects.get(slug="eos")
        response = self.client.get(reverse("admin:shop_product_change", args=[product.pk]))
        self.assertContains(response, "site/admin-languages.js")
        self.assertContains(response, "mt-field-name-da")
        self.assertContains(response, "mt-field-name-de")
        self.assertContains(response, "column-valore_de")


    def test_site_search_includes_public_content_and_excerpts(self):
        Product.objects.create(shipping_weight_kg=0, name="Prodotto ricerca", slug="ricerca-pubblica", price=10,
                               active=True, description="Dettagli della cantina.")
        Product.objects.create(shipping_weight_kg=0, name="Prodotto nascosto", slug="ricerca-nascosta", price=10,
                               description="Dettagli della cantina.")
        Post.objects.create(title="Notizia prova", slug="notizia-prova", published_at=timezone.now(),
                            body="Paragrafo iniziale. " * 20 + "Dettagli della cantina.")
        Post.objects.create(title="Bozza privata", slug="bozza-privata", body="Dettagli della cantina.")
        response = self.client.get(reverse("pages:search"), {"q": "cantina"})
        self.assertContains(response, reverse("pages:contact"))
        self.assertContains(response, "/prodotto/ricerca-pubblica/")
        self.assertContains(response, "/notizia-prova/")
        self.assertNotContains(response, "Prodotto nascosto")
        self.assertNotContains(response, "Bozza privata")
        result = next(item for item in response.context["page_obj"] if item["title"] == "Notizia prova")
        self.assertTrue(result["excerpt"].startswith("…"))
        self.assertIn("Dettagli della cantina.", result["excerpt"])


class CookieNoticeTests(TestCase):
    def test_acknowledgment_remembers_choice_and_rejects_external_redirects(self):
        home = reverse("pages:home")
        action = reverse("pages:acknowledge_cookies")
        self.assertContains(self.client.get(home), "Ho capito")
        self.assertEqual(self.client.get(action).status_code, 405)
        response = self.client.post(action, {"next": "https://example.com"})
        self.assertRedirects(response, home)
        self.assertEqual(response.cookies["cookie_notice"]["max-age"], 180 * 24 * 60 * 60)
        self.assertNotContains(self.client.get(home), "Ho capito")
        self.assertContains(self.client.get(reverse("pages:cookies")), "sessionid")


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CONTACT_EMAIL="public@example.com",
)
class ContactTests(TestCase):
    def test_valid_contact_submission_sends_email_with_visitor_as_reply_to(self):
        url = reverse("pages:contact")
        NotificationSettings.objects.create(store_email="contact@example.com")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {
                "name": "Mario Rossi",
                "email": "visitor@example.com",
                "message": "Vorrei visitare la cantina.",
            })

        self.assertRedirects(response, url)
        self.assertTrue(Mail.objects.get().sent)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["contact@example.com"])
        self.assertEqual(message.reply_to, ["visitor@example.com"])
        self.assertIn("Vorrei visitare la cantina.", message.body)


    def test_smtp_failure_keeps_message_pending_and_reports_it(self):
        from unittest.mock import patch

        NotificationSettings.objects.create(store_email="contact@example.com")
        with patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError):
            response = self.client.post(reverse("pages:contact"), {
                "name": "Mario", "email": "visitor@example.com", "message": "Messaggio di prova",
            }, follow=True)
        self.assertContains(response, "L’invio è in attesa di un nuovo tentativo.")
        self.assertEqual(Mail.objects.get().retry, 1)
        self.assertFalse(Mail.objects.get().sent)


class CertificateTests(TestCase):
    def test_only_active_certificates_are_listed_and_downloadable(self):
        pdf = b"%PDF-1.4"
        with TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root):
            certificate = Certificate.objects.create(
                title="Certificato biologico",
                description='<p><strong>Documento di prova</strong> <a href="/contatti/">Contattaci</a></p>'
                            '<img src="/media/private.png"><script>unsafeCertificate()</script>',
                file=SimpleUploadedFile("biologico.pdf", pdf, content_type="application/pdf"),
            )
            listing = reverse("pages:certificates")
            download = reverse("pages:certificate_download", args=[certificate.pk])
            response = self.client.get(listing)
            self.assertContains(response, certificate.title)
            self.assertContains(response, "<strong>Documento di prova</strong>")
            self.assertContains(response, '<a href="/contatti/" rel="noopener noreferrer">Contattaci</a>')
            self.assertNotContains(response, "private.png")
            self.assertNotContains(response, "unsafeCertificate")
            self.assertContains(response, download)
            response = self.client.get(download)
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="biologico.pdf"')
            self.assertEqual(b"".join(response.streaming_content), pdf)
            response.close()

            certificate.active = False
            certificate.save(update_fields=["active"])
            self.assertNotContains(self.client.get(listing), certificate.title)
            self.assertEqual(self.client.get(download).status_code, 404)
