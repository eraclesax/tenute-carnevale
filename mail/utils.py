import json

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
