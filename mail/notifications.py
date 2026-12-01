from .models import NotificationSettings
from .utils import admin_recipients, deliver_mail


def notify_feedback(preference, subject, body):
    """Accoda l’avviso agli amministratori se la preferenza richiesta è attiva."""
    if not NotificationSettings.objects.filter(pk=1, **{preference: True}).exists():
        return

    recipients = admin_recipients()
    if recipients:
        deliver_mail(subject, body, recipients, after_commit=True)
