import json

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from .models import Mail


def send_msgs():
    """Tenta di inviare le email in coda e restituisce una coppia con il numero di successi e insuccessi."""
    sent = failed = 0
    for message in Mail.objects.filter(sent=False, sending_since__isnull=True).order_by("pk").iterator():
        if message.send():
            sent += 1
        else:
            failed += 1
    return sent, failed


def deliver_mail(subject, body, recipients, *, reply_to=None, after_commit=False):
    """Crea un record Mail da oggetto, corpo e destinatari, lo invia subito o al commit e lo restituisce."""
    message = Mail.objects.create(
        subject_text=subject, txt_text=body, to=list(recipients), reply_to=reply_to,
    )
    if after_commit:
        transaction.on_commit(message.send, robust=True)
    else:
        message.send()
    return message


def safe_jsonify(data):
    """Restituisce una rappresentazione compatibile con JSON, convertendo in stringhe i valori non serializzabili."""
    return json.loads(json.dumps(data, default=str))


def admin_recipients():
    """Restituisce gli indirizzi in ADMINS o quelli dei superutenti attivi."""
    recipients = [email for _, email in settings.ADMINS if email]
    if recipients:
        return recipients
    return list(get_user_model().objects.filter(is_active=True, is_superuser=True)
                .exclude(email="").values_list("email", flat=True).distinct())
