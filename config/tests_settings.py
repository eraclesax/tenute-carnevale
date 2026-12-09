import os
import runpy
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase


class EnvironmentSettingsTests(SimpleTestCase):
    def load(self, **variables):
        with patch.dict(os.environ, variables, clear=True):
            return runpy.run_path(str(Path(__file__).with_name("settings.py")))

    def test_project_defaults_and_requested_overrides(self):
        defaults = self.load()
        self.assertTrue(defaults["DEBUG"])
        self.assertTrue(defaults["DB_IS_SQLITE"])
        self.assertEqual(defaults["FULL_URL"], "http://127.0.0.1:8000/")
        self.assertEqual(defaults["EMAIL_BACKEND"], "django.core.mail.backends.console.EmailBackend")

        configured = self.load(
            DEBUG="True", ALLOW_LOCAL_HOSTS="False", DEBUG_DOMAIN="debug.domain.it",
            LOG_TYPE="file", LOG_LEVEL="warning", CLOG_LEVEL="error",
            CONSOLE_EMAIL="False",
            FULL_URL="https://debug.domain.it/",
        )
        self.assertEqual(configured["ALLOWED_HOSTS"], ["debug.domain.it"])
        self.assertEqual(configured["LOGGING"]["handlers"]["application"]["class"], "logging.FileHandler")
        self.assertEqual(configured["LOGGING"]["root"]["level"], "WARNING")
        self.assertEqual(configured["CLOG_LEVEL"], "ERROR")
        self.assertEqual(configured["EMAIL_BACKEND"], "django.core.mail.backends.smtp.EmailBackend")
        self.assertEqual(configured["STRIPE_PUBLIC_BASE_URL"], "https://debug.domain.it")

    def test_smtp_supports_implicit_tls_on_port_465(self):
        configured = self.load(CONSOLE_EMAIL="False", DJANGO_EMAIL_HOST="smtp.hostinger.com", DJANGO_EMAIL_SSL="1")
        self.assertTrue(configured["EMAIL_USE_SSL"])
        self.assertFalse(configured["EMAIL_USE_TLS"])
        self.assertEqual(configured["EMAIL_PORT"], 465)
        with self.assertRaises(ImproperlyConfigured):
            self.load(DJANGO_EMAIL_SSL="1", DJANGO_EMAIL_TLS="1")

    def test_legacy_names_continue_to_work_and_postgres_can_be_selected(self):
        configured = self.load(
            DJANGO_DEBUG="0", DJANGO_SECRET_KEY="test-config-key", DEBUG_DOMAIN="debug.domain.it",
            DJANGO_DATABASE_LOG_LEVEL="WARNING", DB_IS_SQLITE="False", DB_NAME="shop",
            STRIPE_PUBLIC_BASE_URL="https://payments.example.com/",
        )
        self.assertFalse(configured["DEBUG"])
        self.assertNotIn("debug.domain.it", configured["ALLOWED_HOSTS"])
        self.assertEqual(configured["DATABASES"]["default"]["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(configured["DATABASES"]["default"]["NAME"], "shop")
        self.assertEqual(configured["CLOG_LEVEL"], "WARNING")
        self.assertEqual(configured["EMAIL_BACKEND"], "django.core.mail.backends.console.EmailBackend")
        self.assertEqual(configured["STRIPE_PUBLIC_BASE_URL"], "https://payments.example.com")

    def test_only_console_email_selects_the_transport(self):
        for value, backend in (("True", "console"), ("False", "smtp")):
            with self.subTest(console_email=value):
                configured = self.load(
                    CONSOLE_EMAIL=value, DEBUG_EMAIL="True", DJANGO_EMAIL_BACKEND="legacy.backend",
                )
                self.assertEqual(configured["EMAIL_BACKEND"], f"django.core.mail.backends.{backend}.EmailBackend")
