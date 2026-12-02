from django import forms
from django.utils.translation import gettext_lazy as _

from accounts.forms import (
    ADDRESS_FIELDS, BILLING_ADDRESS_FIELDS, BUSINESS_FIELDS, PRIVATE_FIELDS, SHIPPING_FIELDS,
    AddressDetailsForm, CustomerTypeForm,
)
from accounts.italian_addresses import clean_italian_address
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


class CheckoutForm(forms.ModelForm):
    customer_type = CustomerTypeForm.base_fields["customer_type"]
    separate_billing = forms.BooleanField(
        label=_("Indirizzo di fatturazione diverso da indirizzo di spedizione"), required=False,
    )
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
        for field in SHIPPING_FIELDS:
            self.fields[field].required = True
        self.fields["shipping_region"].required = False
        for field in (*BILLING_ADDRESS_FIELDS, *BUSINESS_FIELDS, *PRIVATE_FIELDS):
            self.fields[field].required = False
        if user is None or not user.is_authenticated:
            self.fields.pop("save_address")

        if self.is_bound:
            data = self.data.copy()
            ignored = BUSINESS_FIELDS if data.get("customer_type") != "business" else PRIVATE_FIELDS
            if not self.fields["separate_billing"].widget.value_from_datadict(data, self.files, "separate_billing"):
                ignored = (*ignored, *BILLING_ADDRESS_FIELDS)
            for field in ignored:
                data.pop(field, None)
            self.data = data

    @property
    def shipping_fields(self):
        return [self[field] for field in SHIPPING_FIELDS]

    @property
    def billing_address_fields(self):
        return [self[field] for field in BILLING_ADDRESS_FIELDS]

    @property
    def private_fields(self):
        return [self[field] for field in PRIVATE_FIELDS]

    @property
    def business_fields(self):
        return [self[field] for field in BUSINESS_FIELDS]

    def clean(self):
        data = super().clean()
        if not (data.get("email") or data.get("phone")) and not ({"email", "phone"} & self.errors.keys()):
            self.add_error(None, _("Inserisci almeno un recapito tra email e numero di telefono."))

        clean_italian_address(self, data, "shipping")
        required = ["shipping_region"]
        if data.get("separate_billing"):
            clean_italian_address(self, data, "billing")
            required.extend(BILLING_ADDRESS_FIELDS)
        else:
            for field in BILLING_ADDRESS_FIELDS:
                shipping_field = "shipping_" + field.removeprefix("billing_")
                if shipping_field in data:
                    data[field] = data[shipping_field]

        if data.get("customer_type") == "business":
            required.extend(BUSINESS_FIELDS)
        elif data.get("customer_type") == "private":
            required.extend(PRIVATE_FIELDS)
        for field in required:
            if not data.get(field) and field not in self.errors:
                self.add_error(field, _("Questo campo è obbligatorio."))
        return data


class ShippingMethodForm(forms.Form):
    method = forms.ChoiceField(label=_("Metodo di spedizione"), widget=forms.RadioSelect)
    payment = forms.ChoiceField(label=_("Metodo di pagamento"), widget=forms.RadioSelect, required=False)

    def __init__(self, *args, choices, payment_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].choices = choices
        self.fields["payment"].choices = payment_choices
