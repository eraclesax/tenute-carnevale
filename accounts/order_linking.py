from urllib.parse import urljoin

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower, Trim
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext as _

from mail.utils import deliver_mail
from shop.models import Order

from .models import User

TOKEN_SALT = "accounts.verify-order-email"


def verification_payload(user):
    """Restituisce i dati firmabili senza includere l’indirizzo nel link."""
    address = salted_hmac(TOKEN_SALT, user.email, secret=str(user.email_verification_key)).hexdigest()
    return [user.pk, address]


def send_email_verification(user, *, welcome=False):
    """Accoda il link di verifica, usando l’email di benvenuto quando l’account è nuovo."""
    if not user.email:
        return
    token = signing.dumps(verification_payload(user), salt=TOKEN_SALT)
    path = reverse("accounts:verify_email", args=[token])
    subject = _("Benvenuto su Tenute Carnevale") if welcome else _("Verifica il tuo indirizzo email")
    deliver_mail(
        f"{subject} · Tenute Carnevale",
        _("Conferma il tuo indirizzo email per trovare nel tuo account gli ordini effettuati come ospite."),
        [user.email], action_url=urljoin(settings.FULL_URL, path),
        action_label=_("Verifica email"), after_commit=True,
    )


def email_token_is_valid(user, token):
    """Verifica firma, scadenza e corrispondenza con l’account e l’indirizzo correnti."""
    try:
        payload = signing.loads(token, salt=TOKEN_SALT, max_age=24 * 60 * 60)
    except signing.BadSignature:
        return False
    return bool(user.email and payload == verification_payload(user))


@transaction.atomic
def claim_guest_orders(user_id):
    """Collega all’account gli ordini ancora disponibili per la sua email verificata."""
    user = User.objects.select_for_update().get(pk=user_id)
    if not user.has_verified_email or not user.is_active:
        return 0
    return Order.objects.filter(user__isnull=True, guest_claimable=True).alias(
        normalized_email=Lower(Trim("email")),
    ).filter(normalized_email=user.verified_email).update(user=user, guest_claimable=False)


@transaction.atomic
def verify_and_claim_orders(user_id, token):
    """Conferma l’indirizzo e collega gli ordini nella stessa transazione."""
    user = User.objects.select_for_update().get(pk=user_id)
    if not user.is_active or not email_token_is_valid(user, token):
        return False
    try:
        with transaction.atomic():
            user.verified_email = user.email.strip().lower()
            user.save(update_fields=("verified_email",))
    except IntegrityError:
        # Un solo account può detenere la verifica per uno stesso indirizzo.
        return False
    claim_guest_orders(user.pk)
    return True


def link_guest_order(order):
    """Associa il nuovo ordine a un account verificato, quando esiste."""
    if not order.guest_claimable or order.user_id is not None:
        return
    owner = User.objects.select_for_update().filter(verified_email=order.email.strip().lower(), is_active=True).first()
    if owner and owner.has_verified_email:
        order.user = owner
        order.guest_claimable = False
        order.save(update_fields=("user", "guest_claimable"))
