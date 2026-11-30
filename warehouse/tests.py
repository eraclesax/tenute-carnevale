from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from product_packaging.models import Confezione
from shop.models import Product


class WarehouseAdminTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name="Vino", slug="vino", price=10)
        self.package = Confezione.objects.create(
            nome="Scatola", prodotto=self.product, costo=2, altezza=20, larghezza=10, lunghezza=12, peso=1,
        )
        self.staff = get_user_model().objects.create(username="magazziniere", is_staff=True)
        self.client.force_login(self.staff)
        self.url = reverse("admin:warehouse_stock")

    def allow_changes(self, *codenames):
        self.staff.user_permissions.add(*Permission.objects.filter(codename__in=codenames))

    def test_staff_can_only_manage_permitted_inventory(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("admin:index")), self.url)
        self.allow_changes("change_product")
        home = self.client.get(reverse("admin:index"))
        apps = home.context["app_list"]
        self.assertContains(home, 'class="app-warehouse module"')
        self.assertEqual([app["name"].lower() for app in apps], sorted(app["name"].lower() for app in apps))
        listing = self.client.get(reverse("admin:shop_product_changelist"))
        self.assertContains(listing, 'id="nav-sidebar"')
        self.assertContains(listing, 'id="warehouse-stock"')
        self.assertContains(listing, self.url)
        page = self.client.get(self.url)
        self.assertContains(page, f"product_{self.product.pk}")
        self.assertNotContains(page, f"package_{self.package.pk}")
        response = self.client.post(self.url, {
            "snapshot": page.context["form"].initial["snapshot"],
            f"product_{self.product.pk}": "5",
            f"package_{self.package.pk}": "9",
        })
        self.assertRedirects(response, self.url)
        self.product.refresh_from_db()
        self.package.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 5)
        self.assertEqual(self.package.stock_quantity, 0)

    def test_saves_together_and_rolls_back_on_invalid_or_stale_quantity(self):
        self.allow_changes("change_product", "change_confezione")
        snapshot = self.client.get(self.url).context["form"].initial["snapshot"]
        product_key = f"product_{self.product.pk}"
        package_key = f"package_{self.package.pk}"
        data = {"snapshot": snapshot, product_key: 3, package_key: -1}
        response = self.client.post(self.url, data)
        self.assertIn(package_key, response.context["form"].errors)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 0)

        data[package_key] = 8
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.package.refresh_from_db()
        self.assertEqual(self.package.stock_quantity, 8)

        snapshot = self.client.get(self.url).context["form"].initial["snapshot"]
        Confezione.objects.filter(pk=self.package.pk).update(stock_quantity=11)
        response = self.client.post(self.url, {"snapshot": snapshot, product_key: 4, package_key: 9})
        self.assertContains(response, "aggiornata nel frattempo")
        self.product.refresh_from_db()
        self.package.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)
        self.assertEqual(self.package.stock_quantity, 11)
