from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from blog.models import Post

from logger.models import Logger
from shop.models import Product

from .models import Mail, NotificationSettings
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

    @override_settings(FULL_URL="https://shop.example.com/")
    def test_branded_mail_archives_multipart_and_escapes_message(self):
        message = deliver_mail(
            "Contatto · Tenute Carnevale", "<script>Test</script>\nSeconda riga",
            ["recipient@example.com"], action_url="https://shop.example.com/", action_label="Visita il sito",
        )
        self.assertTrue(message.sent)
        outgoing = mail.outbox[0]
        self.assertIn("<script>Test</script>", outgoing.body)
        self.assertIn("https://shop.example.com/", outgoing.body)
        html, mimetype = outgoing.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertEqual(html, message.html_text)
        self.assertIn("https://shop.example.com/static/site/photos/tenute-carnevale-email.png", html)
        self.assertIn("&lt;script&gt;Test&lt;/script&gt;<br>Seconda riga", html)
        self.assertNotIn("<script>", html)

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


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ADMINS=[("Admin", "unused@example.com")],
)
class FeedbackNotificationTests(TestCase):
    def test_admin_groups_settings(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        response = self.client.get(reverse("admin:settings_index"))
        groups = response.context["app_list"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["name"], "Impostazioni")
        self.assertEqual([model["name"] for model in groups[0]["models"]], ["Ordini e pagamenti", "Notifiche", "robots.txt"])
        self.assertEqual(groups[0]["models"][0]["admin_url"], reverse("admin:shop_ordersettings_changelist"))
        self.assertContains(self.client.get(reverse("admin:mail_notificationsettings_add")), "Ricevi email alla ricezione di commenti")

    def test_comment_and_review_notifications_are_independent(self):
        product = Product.objects.create(shipping_weight_kg=0, name="Vino della casa", slug="vino-della-casa", price=10, active=True)
        post = Post.objects.create(title="Visita in cantina", slug="visita-in-cantina", published_at=timezone.now())
        feedback = {"nome_utente": "Maria", "email": "maria@example.com", "descrizione": "Grazie!"}
        review = {**feedback, "action": "review", "rating": 5}

        prefs = NotificationSettings.objects.create(email_on_comment=True, feedback_email="moderazione@example.com")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(post.get_absolute_url(), feedback)
            self.client.post(product.get_absolute_url(), review)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["moderazione@example.com"])
        self.assertIn(post.title, mail.outbox[0].body)

        prefs.email_on_comment = False
        prefs.email_on_review = True
        prefs.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(post.get_absolute_url(), feedback)
            self.client.post(product.get_absolute_url(), review)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(product.name, mail.outbox[1].body)
