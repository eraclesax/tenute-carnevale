from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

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
        for value in (log.request, log.exception, log.custom_message, log.web_request.uri, log.web_request.meta,
                      log.web_request.get, log.web_request.post, log.web_request.cookies):
            self.assertNotIn("private-", value or "")
        self.assertIsNone(add_log(level=1))
