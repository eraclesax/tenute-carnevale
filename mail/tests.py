from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from logger.models import Logger

from .models import Mail
from .utils import deliver_mail


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class MailTests(TestCase):
    def test_failed_delivery_can_be_retried_once(self):
        with patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("private backend details")):
            message = deliver_mail("Test", "Body", ["recipient@example.com"])
        self.assertFalse(message.sent)
        self.assertEqual(message.retry, 1)
        self.assertIsNone(message.sending_since)
        self.assertNotIn("private backend details", Logger.objects.get().custom_message)

        call_command("send_mails", verbosity=0)
        message.refresh_from_db()
        self.assertTrue(message.sent)
        self.assertFalse(message.send())
        self.assertEqual(len(mail.outbox), 1)

    def test_staff_preview_requires_permission_and_disables_html_scripts(self):
        message = Mail.objects.create(subject_text="Test", html_text="<p>Private preview</p>")
        url = reverse("mail:render", args=[message.uuid])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user("staff", is_staff=True))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        response = self.client.get(url)
        self.assertContains(response, "Private preview")
        self.assertIn("sandbox", response["Content-Security-Policy"])
        self.assertIn("no-store", response["Cache-Control"])

    @override_settings(
        EMAIL_BACKEND="mail.backends.DebugEmailBackend",
        EMAIL_TRANSPORT_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEBUG_EMAIL_RECIPIENT="debug@example.com",
    )
    def test_debug_backend_redirects_messages_without_altering_archived_recipients(self):
        direct = EmailMessage(
            "Test", "Body", to=["original@example.com"],
            cc=["cc@example.com"], bcc=["bcc@example.com"],
            headers={"To": "header@example.com"},
        )
        direct.send()
        archived = deliver_mail("Order", "Body", ["customer@example.com"])
        self.assertEqual([message.recipients() for message in mail.outbox], [["debug@example.com"]] * 2)
        self.assertNotIn("To", mail.outbox[0].extra_headers)
        self.assertEqual(direct.to, ["original@example.com"])
        self.assertEqual(archived.to, ["customer@example.com"])
