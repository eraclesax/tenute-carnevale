from django import forms
from django.utils.translation import gettext_lazy as _

from accounts.forms import ADDRESS_FIELDS, AddressDetailsForm
from config.forms import PublicPhotoField

from .models import Order, Recensione


class QuantityForm(forms.Form):
    quantity = forms.IntegerField(label=_("Quantità"), min_value=1, max_value=999, initial=1)


class RecensioneForm(forms.ModelForm):
    foto = PublicPhotoField(label=_("Foto"), required=False)

    class Meta:
        model = Recensione
        fields = ("nome_utente", "email", "rating", "descrizione", "foto")
        labels = {"nome_utente": _("Nome utente"), "descrizione": _("Descrizione"), "rating": _("Valutazione")}
        widgets = {"rating": forms.RadioSelect}
        help_texts = {"email": _("L’indirizzo email non sarà pubblicato.")}


class CheckoutForm(AddressDetailsForm):
    save_address = forms.BooleanField(label=_("Salva questi dati per i prossimi ordini"), required=False)

    class Meta(AddressDetailsForm.Meta):
        model = Order
        fields = ("email",) + ADDRESS_FIELDS

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is None or not user.is_authenticated:
            self.fields.pop("save_address")


class ShippingMethodForm(forms.Form):
    method = forms.ChoiceField(label=_("Metodo di spedizione"), widget=forms.RadioSelect)

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].choices = choices
