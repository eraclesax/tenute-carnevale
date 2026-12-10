from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from blog.models import Post, PostImage
from product_packaging.models import ServizioSpedizione, TariffaSpedizione, ZonaSpedizione
from promotions.models import Coupon, Promotion
from shop.models import Category, FasciaPrezzo, ImmagineProdotto, PaeseFasciaPrezzo, PrezzoProdotto, Product


class AdminCopyTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))

    def copy(self, source, namespace):
        """Esegue l’azione attraverso la pagina elenco di Django Admin."""
        url = reverse(f"admin:{namespace}_changelist")
        response = self.client.post(url, {
            "action": "copy_selected_objects", "_selected_action": [source.pk], "index": "0",
        })
        self.assertRedirects(response, url)
        return type(source).objects.exclude(pk=source.pk).get()

    def test_product_copy_keeps_catalog_data_but_starts_inactive_and_without_stock(self):
        category = Category.objects.create(name="Vini", slug="vini")
        product = Product.objects.create(
            name_it="Vino", name_en="Wine", slug="vino", price=10, sku="V1",
            shipping_weight_kg=1, active=True, available=True, stock_quantity=7, likes=3,
        )
        product.categories.add(category)
        ImmagineProdotto.objects.create(prodotto=product, immagine="products/gallery/vino.jpg")
        duplicate = self.copy(product, "shop_product")
        self.assertEqual((duplicate.name_it, duplicate.name_en), ("Vino (copia)", "Wine (copia)"))
        self.assertTrue(duplicate.slug.startswith("vino-copia-"))
        self.assertEqual(list(duplicate.categories.all()), [category])
        self.assertEqual(duplicate.immagini.get().immagine.name, "products/gallery/vino.jpg")
        self.assertEqual((duplicate.active, duplicate.available, duplicate.stock_quantity, duplicate.likes, duplicate.sku),
                         (False, False, 0, 0, None))

    def test_post_copy_shares_image_reference_and_is_unpublished(self):
        post = Post.objects.create(title="Articolo", slug="articolo", body="Testo", published_at=timezone.now(), shares=8)
        PostImage.objects.create(post=post, image="blog/articles/uva.jpg")
        duplicate = self.copy(post, "blog_post")
        self.assertEqual(duplicate.body_images.get().image.name, "blog/articles/uva.jpg")
        self.assertIsNone(duplicate.published_at)
        self.assertEqual(duplicate.shares, 0)

    def test_service_copy_keeps_tariffs_and_uses_a_unique_name(self):
        service = ServizioSpedizione.objects.create(corriere="GLS", nome="Standard", attivo=True)
        zone = ZonaSpedizione.objects.create(nome="Italia")
        TariffaSpedizione.objects.create(servizio=service, zona=zone, formula_importo="5")
        duplicate = self.copy(service, "packaging_serviziospedizione")
        self.assertFalse(duplicate.attivo)
        self.assertEqual(duplicate.tariffe.get().formula_importo, "5")
        self.assertNotEqual(duplicate.nome, service.nome)

    def test_coupon_copy_generates_another_code(self):
        now = timezone.now()
        promotion = Promotion.objects.create(
            name="Promo", kind=Promotion.Kind.COUPON, value=10, starts_at=now, ends_at=now + timedelta(days=1),
        )
        coupon = Coupon.objects.create(promotion=promotion, code="TEST", max_uses=4)
        duplicate = self.copy(coupon, "promotions_coupon")
        self.assertNotEqual(duplicate.code, coupon.code)
        self.assertEqual(duplicate.max_uses, 4)
        self.assertFalse(duplicate.uses.exists())

    def test_pricing_tier_copy_has_prices_and_leaves_existing_country_assignments(self):
        product = Product.objects.create(name="Vino", slug="vino", price=10, shipping_weight_kg=1)
        tier = FasciaPrezzo.objects.create(nome="Italia", predefinita=True)
        PaeseFasciaPrezzo.objects.create(paese="IT", fascia=tier)
        PrezzoProdotto.objects.create(prodotto=product, fascia=tier, importo=12)
        duplicate = self.copy(tier, "shop_fasciaprezzo")
        self.assertFalse(duplicate.predefinita)
        self.assertEqual(duplicate.prezzi.get().importo, 12)
        self.assertEqual(PaeseFasciaPrezzo.objects.get(paese="IT").fascia, tier)
