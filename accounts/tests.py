import re
from urllib.parse import urlencode, urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse


from mail.models import NotificationSettings
from shop.models import Order, Product

from .models import ItalianLocality


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountFlowTests(TestCase):
    def test_register_logout_and_reset_password(self):
        password = "Password-di-prova-637!"
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("accounts:register"), {
                "username": "cliente",
                "email": "cliente@example.com",
                "password1": password,
                "password2": password,
            })
        self.assertRedirects(response, reverse("accounts:profile"))
        user = get_user_model().objects.get(username="cliente")
        self.assertEqual(mail.outbox[0].to, [user.email])
        self.assertIn("Benvenuto", mail.outbox[0].subject)
        self.assertIn("tenute-carnevale-email.png", mail.outbox[0].alternatives[0].content)
        self.assertTrue(user.check_password(password))
        self.assertNotEqual(user.password, password)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        profile = self.client.get(reverse("accounts:profile"))
        self.assertContains(profile, 'class="nav-group nav-account"')
        self.assertContains(profile, f'action="{reverse("accounts:logout")}"')
        self.assertRedirects(self.client.post(reverse("accounts:logout")), reverse("pages:home"))
        guest = self.client.get(reverse("pages:home"))
        login_query = urlencode({"next": reverse("pages:home")})
        self.assertContains(guest, f'href="{reverse("accounts:login")}?{login_query}"')
        self.assertNotContains(guest, 'class="nav-group nav-account"')

        response = self.client.post(reverse("accounts:password_reset"), {"email": user.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        link = re.search(r"http://testserver(\S+)", mail.outbox[1].body).group(1)
        html, mimetype = mail.outbox[1].alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn(f'href="http://testserver{link}"', html)
        self.assertIn("tenute-carnevale-email.png", html)
        confirmation_url = self.client.get(link).url
        new_password = "Nuova-password-459!"
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(confirmation_url, {
                "new_password1": new_password,
                "new_password2": new_password,
            })
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.assertIn("Password aggiornata", mail.outbox[2].subject)
        self.assertNotIn(new_password, mail.outbox[2].body)
        self.assertIn("tenute-carnevale-email.png", mail.outbox[2].alternatives[0].content)
        self.assertTrue(self.client.login(username=user.username, password=new_password))


    def test_registration_claims_matching_guest_orders_only_after_email_confirmation(self):
        other = get_user_model().objects.create_user("altro")
        guest_order = Order.objects.create(email="CLIENTE@example.com", subtotal=20, shipping_cost=7, guest_claimable=True)
        owned_order = Order.objects.create(email="cliente@example.com", subtotal=10, shipping_cost=7, user=other)
        detached_order = Order.objects.create(email="cliente@example.com", subtotal=10, shipping_cost=7)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:register"), {
                "username": "cliente", "email": "cliente@example.com",
                "password1": "Password-di-prova-637!", "password2": "Password-di-prova-637!",
            })
        user = get_user_model().objects.get(username="cliente")
        verification_url = urlsplit(re.search(r"https?://\S+", mail.outbox[0].body).group()).path
        self.client.logout()
        self.assertRedirects(self.client.get(verification_url), reverse("accounts:login") + "?next=" + verification_url)
        guest_order.refresh_from_db()
        self.assertIsNone(guest_order.user_id)

        self.client.force_login(other)
        self.assertRedirects(self.client.get(verification_url), reverse("accounts:profile"))
        guest_order.refresh_from_db()
        self.assertIsNone(guest_order.user_id)

        self.client.logout()
        self.assertRedirects(self.client.post(reverse("accounts:login"), {
            "username": user.username, "password": "Password-di-prova-637!", "next": verification_url,
        }), verification_url, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(verification_url), reverse("accounts:profile"))
        guest_order.refresh_from_db()
        owned_order.refresh_from_db()
        detached_order.refresh_from_db()
        self.assertEqual(guest_order.user_id, user.pk)
        self.assertFalse(guest_order.guest_claimable)
        self.assertEqual(owned_order.user_id, other.pk)
        self.assertIsNone(detached_order.user_id)
        self.assertContains(self.client.get(reverse("accounts:orders")), guest_order.code)

    def test_login_accepts_email_case_insensitively_and_rejects_ambiguous_addresses(self):
        password = "Password-di-prova-637!"
        user = get_user_model().objects.create_user("cliente", email="cliente@example.com", password=password)
        url = reverse("accounts:login")
        credentials = {"username": "CLIENTE@example.com", "password": password}
        self.assertRedirects(self.client.post(url, credentials), reverse("accounts:profile"))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.client.post(reverse("accounts:logout"))
        get_user_model().objects.create_user("altro", email=user.email, password=password)
        self.assertContains(self.client.post(url, credentials), "Accesso non riuscito")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_login_accepts_email_and_requires_active_staff(self):
        password = "Password-di-prova-637!"
        users = get_user_model().objects
        staff = users.create_user("gestore", email="staff@example.com", password=password, is_staff=True)
        users.create_user("cliente", email="cliente@example.com", password=password)
        users.create_user("disattivato", email="disattivato@example.com", password=password,
                          is_staff=True, is_active=False)
        url = reverse("admin:login")

        self.assertContains(self.client.get(url), "Nome utente o email")
        for email in ("cliente@example.com", "disattivato@example.com"):
            with self.subTest(email=email):
                self.assertEqual(self.client.post(url, {"username": email, "password": password}).status_code, 200)
                self.assertNotIn("_auth_user_id", self.client.session)

        for identifier in ("STAFF@example.com", staff.username):
            with self.subTest(identifier=identifier):
                destination = reverse("admin:index")
                response = self.client.post(url, {"username": identifier, "password": password, "next": destination})
                self.assertRedirects(response, destination)
                self.assertEqual(self.client.session["_auth_user_id"], str(staff.pk))
                self.client.logout()

    def test_login_returns_to_previous_page_and_keeps_guest_cart(self):
        password = "Password-di-prova-637!"
        get_user_model().objects.create_user(username="cliente", password=password)
        product = Product.objects.create(
            shipping_weight_kg=0,
            name="Vino", slug="vino", price="10.00", active=True, available=True, stock_quantity=3,
        )
        self.client.post(product.get_absolute_url(), {"quantity": 2})
        prices_before_login = self.client.session["cart_prices"]
        previous = reverse("shop:catalog") + "?availability=available&q=Vino"
        login = reverse("accounts:login")
        destination = login + "?" + urlencode({"next": previous})
        self.assertContains(self.client.get(previous), f'href="{destination}"')
        self.assertContains(self.client.get(destination), f'name="next" value="{previous.replace("&", "&amp;")}"')
        self.assertRedirects(self.client.post(login, {
            "username": "cliente", "password": password, "next": previous,
        }), previous)
        self.assertEqual(self.client.session["product_cart"], {str(product.pk): 2})
        self.assertEqual(self.client.session["cart_prices"], prices_before_login)

        self.client.post(reverse("accounts:logout"))
        self.assertRedirects(self.client.post(login, {
            "username": "cliente", "password": password, "next": "https://example.com/",
        }), reverse("accounts:profile"))


class AccountMessageTests(TestCase):
    def test_invalid_registration_shows_a_django_message(self):
        response = self.client.post(reverse("accounts:register"), {"username": "cliente"})
        self.assertContains(response, "Correggi i campi indicati.")
        self.assertContains(response, 'class="notice notice-error"')


class CustomerAreaTests(TestCase):
    def setUp(self):
        self.customer = get_user_model().objects.create_user("cliente", email="old@example.com", password="test-pass-123")
        self.other = get_user_model().objects.create_user("altro")
        self.client.force_login(self.customer)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_profile_requires_current_password_for_email_changes(self):
        url = reverse("accounts:profile")
        fields = {"first_name": "Mario", "last_name": "Rossi", "email": "new@example.com"}
        self.assertContains(self.client.post(url, fields), "Inserisci la password attuale")
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.email, "old@example.com")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(url, {**fields, "current_password": "test-pass-123"}), url)
        self.assertEqual([message.to for message in mail.outbox], [["old@example.com"], ["new@example.com"]])
        self.assertTrue(all(message.alternatives[0].mimetype == "text/html" for message in mail.outbox))
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.email, "new@example.com")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", CONTACT_EMAIL="public@example.com")
    def test_order_request_is_delivered_for_order_owner(self):
        NotificationSettings.objects.create(store_email="shop@example.com")
        order = Order.objects.create(user=self.customer, shipping_cost=5, subtotal=20, shipping_notes="Suonare")
        url = reverse("accounts:order_detail", args=[order.reference])
        page = self.client.get(url)
        self.assertContains(page, "In attesa di revisione")
        self.assertContains(page, "⏳")
        self.assertContains(page, "Suonare")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(url, {"message": "Quando verrà spedito?"}), url)
        self.assertEqual(mail.outbox[0].to, ["shop@example.com"])
        self.assertEqual(mail.outbox[0].reply_to, [self.customer.email])
        self.assertIn(order.code, mail.outbox[0].subject)
        self.assertIn("Quando verrà spedito?", mail.outbox[0].body)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, {"message": "Test"}).status_code, 404)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_delete_account_requires_post_and_preserves_orders(self):
        order = Order.objects.create(
            user=self.customer, email=self.customer.email, shipping_cost=5, subtotal=20,
        )
        customer_id = self.customer.pk
        url = reverse("accounts:delete_account")
        self.assertContains(self.client.get(url), "Conferma la cancellazione")
        self.assertTrue(get_user_model().objects.filter(pk=customer_id).exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(url), reverse("pages:home"))
        self.assertEqual(mail.outbox[0].to, ["old@example.com"])
        self.assertIn("Account cancellato", mail.outbox[0].subject)
        self.assertIn("tenute-carnevale-email.png", mail.outbox[0].alternatives[0].content)
        self.assertFalse(get_user_model().objects.filter(pk=customer_id).exists())
        self.assertNotIn("_auth_user_id", self.client.session)
        order.refresh_from_db()
        self.assertIsNone(order.user_id)
        self.assertEqual(order.email, self.customer.email)

    def test_saves_foreign_addresses_without_italian_fiscal_codes(self):
        url = reverse("accounts:address_add")
        shipping = {
            "shipping_first_name": "Mario", "shipping_last_name": "Rossi", "shipping_country": "DK",
            "shipping_address_line_1": "Testvej 1", "shipping_city": "Copenaghen",
            "shipping_postal_code": "1050", "shipping_region": "Hovedstaden",
        }
        for customer_type, details in (
            ("private", {"billing_first_name": "Mario", "billing_last_name": "Rossi"}),
            ("business", {"billing_company_name": "Azienda", "billing_vat_number": "DK123"}),
        ):
            with self.subTest(customer_type=customer_type):
                self.assertRedirects(self.client.post(url, {
                    **shipping, **details, "customer_type": customer_type, "label": customer_type,
                }), reverse("accounts:addresses"))
                address = self.customer.saved_addresses.get(label=customer_type)
                self.assertEqual(address.billing_country, "DK")
                self.assertEqual(address.billing_tax_id, "")
                self.assertEqual(address.billing_recipient_code, "")

    def test_default_address_and_ownership(self):
        ItalianLocality.objects.create(postal_code="85022", city="Barile", province="Potenza")
        url = reverse("accounts:address_add")
        fields = {
            "label": "Casa", "customer_type": "private", "shipping_first_name": "Mario", "shipping_last_name": "Rossi",
            "shipping_address_line_1": "Via Roma 1", "shipping_city": "Barile", "shipping_country": "IT",
            "billing_first_name": "Mario", "billing_last_name": "Rossi", "billing_address_line_1": "Via Roma 1",
            "billing_city": "Barile", "billing_country": "IT", "billing_tax_id": "RSSMRA85T10A562S",
            "shipping_postal_code": "85022",
        }
        invalid = self.client.post(url, {**fields, "billing_tax_id": "RSSMRA85T10A562A"})
        self.assertIn("billing_tax_id", invalid.context["form"].errors)
        fields["billing_tax_id"] = "rssmra85t10a56nh"
        self.assertRedirects(self.client.post(url, fields), reverse("accounts:addresses"))
        address = self.customer.saved_addresses.get(label="Casa")
        self.assertTrue(address.is_default)
        self.assertEqual(address.billing_tax_id, "RSSMRA85T10A56NH")
        self.assertEqual(address.shipping_address_line_2, "")
        self.assertEqual(address.billing_address_line_2, "")
        self.assertEqual(address.shipping_region, "Potenza")
        self.assertEqual(address.billing_region, "Potenza")
        self.assertEqual(address.billing_postal_code, "85022")
        self.assertEqual(address.billing_address_line_1, address.shipping_address_line_1)
        self.assertFalse(self.client.get(reverse("accounts:address_edit", args=[address.pk]))
                         .context["form"]["separate_billing"].value())
        self.client.post(url, {**fields, "label": "Ufficio"})
        office = self.customer.saved_addresses.get(label="Ufficio")
        action = reverse("accounts:address_action", args=[office.pk])
        selection = reverse("accounts:address_default")
        self.assertRedirects(self.client.post(selection, {
            "action": "default", "default_address": office.pk,
        }), reverse("accounts:addresses"))
        self.assertEqual(self.customer.saved_addresses.get(is_default=True).pk, office.pk)
        self.client.post(action, {"action": "remove"})
        self.assertEqual(self.customer.saved_addresses.get(is_default=True).label, "Casa")

        self.client.force_login(self.other)
        pk = self.customer.saved_addresses.get().pk
        self.assertEqual(self.client.get(reverse("accounts:address_edit", args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(selection, {
            "action": "default", "default_address": pk,
        }).status_code, 404)
        self.assertEqual(self.client.post(reverse("accounts:address_action", args=[pk]), {"action": "remove"}).status_code, 404)
