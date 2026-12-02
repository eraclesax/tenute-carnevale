from urllib.parse import urljoin

from django.conf import settings
from django.urls import reverse
from django.utils.formats import number_format
from django.utils.translation import gettext as _, override

from mail.models import NotificationSettings
from mail.utils import admin_recipients, deliver_mail

from .models import Order


def order_amount(amount, currency):
    """Formatta un importo nella lingua e nella valuta della comunicazione."""
    return f"{number_format(amount, decimal_pos=2)} {currency}"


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
        details = []
        if order.status == Order.Status.RECEIVED:
            details.extend(
                (f"{line.quantity} × {line.product_name}", order_amount(line.total, order.currency))
                for line in order.lines.all()
            )
            details.extend((
                (_("Subtotale prodotti"), order_amount(order.subtotal, order.currency)),
                (_("Spedizione e confezionamento"), order_amount(order.shipping_cost, order.currency)),
            ))
            if order.payment_fee:
                details.append((_("Supplemento di pagamento"), order_amount(order.payment_fee, order.currency)))
            details.append((_("Totale"), order_amount(order.total, order.currency)))

        preferences = NotificationSettings.objects.filter(pk=1).first()
        social_links = (
            [(name, url) for name, url in (("Instagram", preferences.instagram_url), ("Facebook", preferences.facebook_url)) if url]
            if preferences else []
        )
        deliver_mail(
            f"{subject} · Tenute Carnevale", body, [order.email], heading=subject, reference=reference,
            action_url=action_url, action_label=_("Dettagli ordine"), after_commit=True, details=details,
            thanks=_("Grazie per aver scelto Tenute Carnevale."),
            social_intro=_("Seguici anche sui nostri canali social."), social_links=social_links,
        )


def notify_store(order, config):
    """Programma l’avviso di nuovo ordine all’indirizzo configurato per il negozio."""
    recipients = [config.notification_email] if config.notification_email else admin_recipients()
    if recipients:
        locality = " ".join(filter(None, (order.shipping_postal_code, order.shipping_city, order.shipping_region)))
        address = "\n".join(filter(None, (
            f"{order.shipping_first_name} {order.shipping_last_name}".strip(),
            order.shipping_address_line_1, order.shipping_address_line_2, locality, str(order.shipping_country.name),
        )))
        details = [
            ("Servizio di spedizione", order.shipping_method),
            ("Indirizzo di spedizione", address),
            ("Metodo di pagamento scelto", order.payment_label or "Da scegliere"),
            ("Totale ordine", order_amount(order.total, order.currency)),
        ]
        point = getattr(getattr(order, "ecoparceldraft", None), "delivery_point", None)
        if point:
            details.insert(2, ("Punto di ritiro", " · ".join(str(value) for value in (
                point.get("name") or point["id"], point.get("address"), point.get("postcode"), point.get("city"),
            ) if value)))
        if order.shipping_notes:
            details.append(("Note di spedizione", order.shipping_notes))
        deliver_mail(
            "Nuovo ordine · Tenute Carnevale", f"Ordine {order.code} ricevuto.",
            recipients, reference=order.code, after_commit=True, details=details,
            action_url=urljoin(settings.FULL_URL, reverse("admin:shop_order_change", args=[order.pk])),
            action_label="Apri l’ordine in Django Admin",
        )
