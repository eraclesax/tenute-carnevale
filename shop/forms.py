from django import forms
from django.utils.translation import gettext_lazy as _

from accounts.forms import (
    ADDRESS_FIELDS, BILLING_ADDRESS_FIELDS, BUSINESS_FIELDS, PRIVATE_FIELDS, SHIPPING_FIELDS,
    AddressDetailsForm, CustomerTypeForm,
)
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
        self.fields.pop("billing_first_name")
        self.fields.pop("billing_last_name")
        for field in (*BILLING_ADDRESS_FIELDS, *BUSINESS_FIELDS):
            self.fields[field].required = False
        if user is None or not user.is_authenticated:
            self.fields.pop("save_address")

        if self.is_bound:
            data = self.data.copy()
            ignored = BUSINESS_FIELDS if data.get("customer_type") != "business" else ("billing_tax_id",)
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
    def business_fields(self):
        return [self[field] for field in BUSINESS_FIELDS]

    def clean(self):
        data = super().clean()
        if data.get("separate_billing"):
            for field in ("billing_address_line_1", "billing_city", "billing_country"):
                if not data.get(field) and field not in self.errors:
                    self.add_error(field, _("Questo campo è obbligatorio."))
        else:
            for field in BILLING_ADDRESS_FIELDS:
                shipping_field = "shipping_" + field.removeprefix("billing_")
                if shipping_field in data:
                    data[field] = data[shipping_field]

        if data.get("customer_type") == "business":
            for field in ("billing_company_name", "billing_vat_number"):
                if not data.get(field) and field not in self.errors:
                    self.add_error(field, _("Questo campo è obbligatorio."))
        elif data.get("customer_type") == "private":
            data["billing_first_name"] = data.get("shipping_first_name", "")
            data["billing_last_name"] = data.get("shipping_last_name", "")
            if str(data.get("billing_country", "")) == "IT" and not data.get("billing_tax_id") and "billing_tax_id" not in self.errors:
                self.add_error("billing_tax_id", _("Inserisci il codice fiscale per la fatturazione in Italia."))
        return data


class ShippingMethodForm(forms.Form):
    method = forms.ChoiceField(label=_("Metodo di spedizione"), widget=forms.RadioSelect)

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].choices = choices
