from urllib.parse import urljoin

from django.conf import settings
from django.urls import reverse

from .models import NotificationSettings
from .utils import deliver_mail


def notify_feedback(preference, subject, body):
    """Accoda l’avviso quando il tipo di notifica ha un destinatario configurato."""
    email = NotificationSettings.objects.filter(pk=1, **{preference: True}).values_list(
        "feedback_email", flat=True,
    ).first()
    if email:
        deliver_mail(subject, body, [email], after_commit=True)


def store_notification_email():
    """Restituisce il destinatario configurato per ordini e comunicazioni al negozio."""
    return NotificationSettings.objects.filter(pk=1).values_list("store_email", flat=True).first() or ""


def notify_request_error(log):
    """Invia al destinatario configurato un collegamento al log della richiesta."""
    preferences = NotificationSettings.objects.filter(pk=1).first()
    if not preferences or not preferences.error_email or not preferences.error_level:
        return
    if log.level < preferences.error_level:
        return
    deliver_mail(
        f"{log.get_level_display()} nel sito · Tenute Carnevale",
        log.custom_message,
        [preferences.error_email],
        action_url=urljoin(settings.FULL_URL, reverse("admin:logger_logger_change", args=[log.pk])),
        action_label="Apri il registro in Django Admin",
    )
