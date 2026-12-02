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
        fields = ("email", "phone", "customer_type") + ADDRESS_FIELDS
        labels = {**AddressDetailsForm.Meta.labels, "phone": _("Numero di telefono")}
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = False
        if user is None or not user.is_authenticated:
            self.fields.pop("save_address")

    def clean(self):
        data = super().clean()
        if not (data.get("email") or data.get("phone")) and not ({"email", "phone"} & self.errors.keys()):
            self.add_error(None, _("Inserisci almeno un recapito tra email e numero di telefono."))
        return data


class ShippingMethodForm(forms.Form):
    method = forms.ChoiceField(label=_("Metodo di spedizione"), widget=forms.RadioSelect)
    payment = forms.ChoiceField(label=_("Metodo di pagamento"), widget=forms.RadioSelect, required=False)
    shipping_notes = Order._meta.get_field("shipping_notes").formfield(widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, choices, payment_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].choices = choices
        self.fields["payment"].choices = payment_choices
