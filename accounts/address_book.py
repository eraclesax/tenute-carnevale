from django.db import transaction

from .forms import ADDRESS_FIELDS
from .models import User


def address_values(address):
    """Estrae da un indirizzo o ordine i campi della rubrica e li restituisce come dizionario di stringhe."""
    return {field: str(getattr(address, field)) for field in ADDRESS_FIELDS}


def locked_address_book(user):
    """Blocca la riga dell’utente nella transazione corrente e restituisce il queryset dei suoi indirizzi."""
    User.objects.select_for_update().get(pk=user.pk)
    return user.saved_addresses.all()


@transaction.atomic
def save_order_address(user, order):
    """Salva i dati dell’ordine nella rubrica dell’utente se assenti. Imposta il primo indirizzo come predefinito."""
    addresses = locked_address_book(user)
    fields = {**address_values(order), "customer_type": order.customer_type}
    if not addresses.filter(**fields).exists():
        addresses.create(
            user=user, **fields, label=order.shipping_address_line_1[:100], is_default=not addresses.exists(),
        )
