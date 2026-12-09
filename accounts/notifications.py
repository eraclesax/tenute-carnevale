from urllib.parse import urljoin

from django.conf import settings
from django.urls import reverse
from django.utils.translation import gettext as _

from mail.utils import deliver_mail


def notify_account(email, subject, body, *, profile_link=False):
    """Accoda un avviso account con il template aziendale, se è disponibile un destinatario."""
    if not email:
        return
    deliver_mail(
        f"{subject} · Tenute Carnevale", body, [email],
        action_url=urljoin(settings.FULL_URL, reverse("accounts:profile")) if profile_link else None,
        action_label=_("Il mio account") if profile_link else None,
        after_commit=True,
    )


def notify_password_updated(email):
    """Avvisa il titolare dopo una modifica riuscita della password."""
    notify_account(
        email, _("Password aggiornata"),
        _("La password del tuo account è stata aggiornata. Se non hai effettuato tu la modifica, contattaci."),
    )
