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
    details=(), thanks="", social_intro="", social_links=(),
):
    """Archivia e invia un messaggio con versione testuale e template HTML aziendale."""
    sections = [body]
    if details:
        sections.append("\n".join(f"{label} · {value}" for label, value in details))
    if action_url:
        sections.append(f"{action_label}\n{action_url}")
    if thanks:
        sections.append(thanks)
    if social_links:
        sections.append("\n".join([social_intro, *(f"{name} · {url}" for name, url in social_links)]))
    plain_text = "\n\n".join(sections)
    message = Mail.objects.create(
        subject_text=subject, txt_text=plain_text, to=list(recipients), reply_to=reply_to,
        template_html="mail/message.html",
        context={
            "heading": heading or subject.split(" · Tenute Carnevale", 1)[0],
            "message": body,
            "details": details,
            "thanks": thanks,
            "social_intro": social_intro,
            "social_links": social_links,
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
