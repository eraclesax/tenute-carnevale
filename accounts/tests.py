import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountFlowTests(TestCase):
    def test_register_logout_and_reset_password(self):
        password = "Password-di-prova-637!"
        response = self.client.post(reverse("accounts:register"), {
            "username": "cliente",
            "email": "cliente@example.com",
            "password1": password,
            "password2": password,
        })
        self.assertRedirects(response, reverse("accounts:home"))
        user = get_user_model().objects.get(username="cliente")
        self.assertTrue(user.check_password(password))
        self.assertNotEqual(user.password, password)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.client.post(reverse("accounts:logout"))

        response = self.client.post(reverse("accounts:password_reset"), {"email": user.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        confirmation_url = self.client.get(link).url
        new_password = "Nuova-password-459!"
        response = self.client.post(confirmation_url, {
            "new_password1": new_password,
            "new_password2": new_password,
        })
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.assertTrue(self.client.login(username=user.username, password=new_password))


class AccountMessageTests(TestCase):
    def test_invalid_registration_shows_a_django_message(self):
        response = self.client.post(reverse("accounts:register"), {"username": "cliente"})
        self.assertContains(response, "Correggi i campi indicati.")
        self.assertContains(response, 'class="notice notice-error"')
