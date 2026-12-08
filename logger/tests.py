from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse

from mail.models import NotificationSettings

from .middlewares import CurrentUserMiddleware, ErrorMiddleware, get_current_user
from .models import Logger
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
