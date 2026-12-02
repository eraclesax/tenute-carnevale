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


def deliver_mail(
    subject, body, recipients, *, reply_to=None, after_commit=False,
    heading=None, reference=None, action_url=None, action_label=None,
):
    """Archivia e invia un messaggio con versione testuale e template HTML aziendale."""
    plain_text = f"{body}\n\n{action_label}\n{action_url}" if action_url else body
    message = Mail.objects.create(
        subject_text=subject, txt_text=plain_text, to=list(recipients), reply_to=reply_to,
        template_html="mail/message.html",
        context={
            "heading": heading or subject.split(" · Tenute Carnevale", 1)[0],
            "message": body,
            "reference": reference,
            "action_url": action_url,
            "action_label": action_label,
        },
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
