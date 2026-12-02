from urllib.parse import urljoin

from django.conf import settings
from django.urls import reverse
from django.utils.translation import gettext as _, override

from mail.utils import admin_recipients, deliver_mail

from .models import Order


def notify_customer(order, *, payment_received=False):
    """Programma la notifica per lo stato dell’ordine o per l’incasso del contrassegno."""
    if not order.email:
        return
    with override(order.language):
        reference = order.code
        if payment_received:
            subject = _("Pagamento confermato")
            body = _("Abbiamo ricevuto il pagamento in contrassegno per l’ordine %(reference)s.") % {"reference": reference}
        elif order.status == Order.Status.RECEIVED:
            subject = _("Ordine accettato") if order.accepted_at else _("Ordine ricevuto")
            body = (
                _("Abbiamo accettato il tuo ordine %(reference)s.") if order.accepted_at
                else _("Abbiamo ricevuto l’ordine %(reference)s. Ti comunicheremo l’esito della revisione.")
            ) % {"reference": reference}
        elif order.status == Order.Status.PROCESSING and order.is_cash_on_delivery:
            subject = _("Ordine in elaborazione")
            body = _("Il tuo ordine %(reference)s è in elaborazione. Pagherai alla consegna.") % {"reference": reference}
        elif order.status == Order.Status.PROCESSING:
            subject = _("Pagamento confermato")
            body = _("Abbiamo confermato il pagamento. Il tuo ordine %(reference)s è in elaborazione.") % {
                "reference": reference,
            }
        elif order.status == Order.Status.DELETED:
            subject = _("Ordine annullato")
            body = _("Il tuo ordine %(reference)s è stato annullato.") % {"reference": reference}
            if order.cancellation_reason:
                body += "\n" + _("Motivo dell’annullamento: %(reason)s") % {"reason": order.cancellation_reason}
        elif order.status == Order.Status.SHIPPED:
            subject = _("Ordine spedito")
            body = _("Il tuo ordine %(reference)s è stato spedito.") % {"reference": reference}
            if order.tracking_number:
                body += "\n" + _("Numero di tracciamento: %(tracking)s") % {"tracking": order.tracking_number}
        else:
            return
        action_url = (
            urljoin(settings.FULL_URL, reverse("accounts:order_detail", args=[order.reference]))
            if order.user_id else None
        )
        deliver_mail(
            f"{subject} · Tenute Carnevale", body, [order.email], heading=subject, reference=reference,
            action_url=action_url, action_label=_("Dettagli ordine"), after_commit=True,
        )


def notify_store(order, config):
    """Programma l’avviso di nuovo ordine all’indirizzo configurato per il negozio."""
    recipients = [config.notification_email] if config.notification_email else admin_recipients()
    if recipients:
        deliver_mail(
            "Nuovo ordine · Tenute Carnevale", f"Ordine {order.code} ricevuto.",
            recipients, reference=order.code, after_commit=True,
            action_url=urljoin(settings.FULL_URL, reverse("admin:shop_order_change", args=[order.pk])),
            action_label="Apri l’ordine in Django Admin",
        )
