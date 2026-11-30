from functools import partial

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.utils.translation import gettext as _, override

from .models import Order


def notify_customer(order):
    with override(order.language):
        reference = str(order.reference)
        if order.status == Order.Status.RECEIVED:
            subject = _("Ordine accettato") if order.accepted_at else _("Ordine ricevuto")
            body = (
                _("Abbiamo accettato il tuo ordine %(reference)s.") if order.accepted_at
                else _("Abbiamo ricevuto l’ordine %(reference)s. Ti comunicheremo l’esito della revisione.")
            ) % {"reference": reference}
        elif order.status == Order.Status.PROCESSING:
            subject = _("Pagamento confermato")
            body = _("Abbiamo confermato il pagamento. Il tuo ordine %(reference)s è in elaborazione.") % {
                "reference": reference,
            }
        else:
            subject = _("Ordine spedito")
            body = _("Il tuo ordine %(reference)s è stato spedito.") % {"reference": reference}
            if order.tracking_number:
                body += "\n" + _("Numero di tracciamento: %(tracking)s") % {"tracking": order.tracking_number}
        transaction.on_commit(partial(send_mail, f"{subject} · Tenute Carnevale", body, None, [order.email]), robust=True)


def notify_store(order, config):
    if config.notification_email:
        recipients = [config.notification_email]
    else:
        recipients = [email for _, email in settings.ADMINS if email]
        if not recipients:
            recipients = list(get_user_model().objects.filter(
                is_active=True, is_superuser=True,
            ).exclude(email="").values_list("email", flat=True).distinct())
    if recipients:
        transaction.on_commit(partial(
            send_mail, "Nuovo ordine · Tenute Carnevale",
            f"Ordine {order.reference} ricevuto.", None, recipients,
        ), robust=True)
