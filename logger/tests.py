from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse

from mail.models import NotificationSettings

from .middlewares import CurrentUserMiddleware, ErrorMiddleware, get_current_user
from .models import Logger, WebRequest
from .utils import add_log


class RequestLogTests(TestCase):
    def test_failure_records_route_without_credentials_or_payload(self):
        path = reverse("accounts:password_reset_confirm", args=["sample", "private-token"])
        request = RequestFactory().post(
            f"{path}?secret=private-query", {"password": "private-password"},
            HTTP_AUTHORIZATION="Bearer private-auth", HTTP_COOKIE="sessionid=private-session",
        )
        request.user = get_user_model().objects.create_user("customer")
        request.resolver_match = resolve(path)

        def handle(request):
            try:
                raise ValueError("private-exception")
            except ValueError as exc:
                ErrorMiddleware(lambda request: None).process_exception(request, exc)

        CurrentUserMiddleware(handle)(request)
        self.assertIsNone(get_current_user())
        log = Logger.objects.get()
        self.assertEqual(log.user, request.user)
        self.assertEqual(log.web_request.path, "mio-account/reset/<uidb64>/<token>/")
        self.assertIn("ValueError: private-exception", log.exception)
        for value in (log.request, log.custom_message, log.web_request.uri, log.web_request.meta,
                      log.web_request.get, log.web_request.post, log.web_request.cookies):
            self.assertNotIn("private-", value or "")
        self.assertIsNone(add_log(level=1))

    def test_blog_exception_creates_one_log_with_class_and_method(self):
        self.client.raise_request_exception = False
        with patch("blog.views.PostFilterForm", side_effect=ValueError("private-error")):
            response = self.client.get(reverse("blog:list"))
        self.assertEqual(response.status_code, 500)
        log = Logger.objects.get()
        self.assertEqual(log.custom_message, "Exception in blog.views.PostList.get_queryset (ValueError)")
        self.assertIn("Traceback (most recent call last):", log.exception)
        self.assertIn("in get_queryset", log.exception)
        self.assertIn("ValueError: private-error", log.exception)

    def test_error_response_without_exception_is_logged(self):
        response = self.client.get(reverse("blog:like", args=["example"]))
        self.assertEqual(response.status_code, 405)
        log = Logger.objects.get()
        self.assertEqual(log.custom_message, "HTTP 405 in blog.views.like_post")
        self.assertEqual(log.level, 3)
        self.assertIsNone(log.exception)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_request_error_notification_uses_threshold_and_links_to_log(self):
        preferences = NotificationSettings.objects.create(
            error_email="errori@example.com", error_level=NotificationSettings.ErrorLevel.ERROR,
        )
        self.client.raise_request_exception = False
        with self.captureOnCommitCallbacks(execute=True):
            self.client.get(reverse("blog:like", args=["example"]))
        self.assertEqual(len(mail.outbox), 0)

        with patch("blog.views.PostFilterForm", side_effect=ValueError("private-error")):
            with self.captureOnCommitCallbacks(execute=True):
                self.client.get(reverse("blog:list"))
        log = Logger.objects.get(level=4)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [preferences.error_email])
        self.assertIn(reverse("admin:logger_logger_change", args=[log.pk]), mail.outbox[0].body)
        self.assertNotIn("private-error", mail.outbox[0].body)



class LogAdminTests(TestCase):
    @override_settings(DATA_UPLOAD_MAX_NUMBER_FIELDS=30)
    def test_bulk_confirmation_deletes_filtered_rows_without_posting_all_ids(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        Logger.objects.bulk_create([Logger(level=3) for _ in range(12000)] + [Logger(level=4)])
        url = reverse("admin:logger_logger_changelist") + "?level__exact=3"
        first_id = Logger.objects.filter(level=3).first().pk
        confirmation = self.client.post(url, {
            "action": "delete_in_batches", "index": "0", "select_across": "1", "_selected_action": first_id,
        })
        self.assertContains(confirmation, "12000")
        self.assertEqual(confirmation.content.count(b'name="_selected_action"'), 1)
        new_log = Logger.objects.create(level=3)
        result = self.client.post(url, {
            "action": "delete_in_batches", "select_across": "1", "_selected_action": "0",
            "confirm_delete": "1", "upper_pk": confirmation.context["upper_pk"],
        })
        self.assertRedirects(result, url)
        self.assertEqual(list(Logger.objects.filter(level=3)), [new_log])
        self.assertEqual(Logger.objects.filter(level=4).count(), 1)

    @patch("config.geoip.ip_location", return_value=("IT", "Basilicata"))
    def test_activity_and_itinerary_exclude_diagnostic_requests_and_known_bots(self, location):
        visitor = {"REMOTE_ADDR": "203.0.113.10", "HTTP_USER_AGENT": "Mozilla/5.0"}
        self.client.get(reverse("pages:home"), **visitor)
        self.client.post(reverse("pages:search"), **visitor)
        self.client.get(reverse("blog:list"), **{**visitor, "HTTP_USER_AGENT": "Mozilla/5.0 (Googlebot/2.1)"})
        self.assertEqual(WebRequest.objects.filter(is_activity=True).count(), 2)
        self.assertEqual(WebRequest.objects.filter(is_activity=False).count(), 1)

        url = reverse("admin:logger_visitorrequest_itineraries")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        summary = self.client.get(url)
        self.assertContains(summary, "203.0.113.10")
        self.assertContains(summary, "Basilicata")
        self.assertEqual(summary.context["page"][0].requests, 2)
        timeline = self.client.get(url, {"ip": "203.0.113.10"})
        self.assertEqual([row.method for row in timeline.context["page"]], ["GET", "POST"])
        self.assertContains(timeline, "Basilicata", count=2)
        diagnostic = WebRequest.objects.get(is_activity=False)
        self.assertEqual((str(diagnostic.ip_country), diagnostic.ip_region), ("IT", "Basilicata"))
        self.assertEqual([row.status_code for row in timeline.context["page"]], [200, 405])
        self.assertContains(self.client.get(reverse("admin:logger_visitorrequest_changelist")), "Itinerari per IP")


    @patch("logger.utils.save_request_metadata", side_effect=RuntimeError("Activity unavailable"))
    def test_activity_failure_preserves_the_response(self, save_request):
        with self.assertLogs("logger.utils", level="WARNING"):
            response = self.client.get(reverse("pages:home"), HTTP_USER_AGENT="Mozilla/5.0")
        self.assertEqual(response.status_code, 200)
