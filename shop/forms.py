from django import forms
from django.utils.translation import gettext_lazy as _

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
        help_texts = {"email": _("L’indirizzo email non sarà pubblicato.")}


class CustomerTypeForm(forms.Form):
    customer_type = forms.ChoiceField(
        label=_("Tipo di acquisto"),
        choices=(("private", _("Privato")), ("business", _("Azienda"))),
        widget=forms.RadioSelect,
    )


CONTACT_FIELDS = ("email",)
SHIPPING_FIELDS = (
    "shipping_first_name", "shipping_last_name", "shipping_address_line_1", "shipping_address_line_2",
    "shipping_city", "shipping_postal_code", "shipping_region", "shipping_country",
)
BILLING_ADDRESS_FIELDS = (
    "billing_address_line_1", "billing_address_line_2", "billing_city",
    "billing_postal_code", "billing_region", "billing_country",
)
PRIVATE_FIELDS = ("billing_first_name", "billing_last_name", "billing_tax_id")
BUSINESS_FIELDS = ("billing_company_name", "billing_vat_number", "billing_recipient_code")
ADDRESS_LABELS = {
    "first_name": _("Nome"), "last_name": _("Cognome"),
    "address_line_1": _("Indirizzo e numero civico"), "address_line_2": _("Complemento indirizzo"),
    "city": _("Città"), "postal_code": _("Codice postale"),
    "region": _("Regione o provincia"), "country": _("Paese"),
}


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = CONTACT_FIELDS + SHIPPING_FIELDS + BILLING_ADDRESS_FIELDS + PRIVATE_FIELDS + BUSINESS_FIELDS
        labels = {
            f"{prefix}_{field}": label for prefix in ("shipping", "billing") for field, label in ADDRESS_LABELS.items()
        } | {
            "email": _("Email"), "billing_tax_id": _("Codice fiscale"),
            "billing_company_name": _("Denominazione"), "billing_vat_number": _("Partita IVA"),
            "billing_recipient_code": _("Codice destinatario"),
        }

    def __init__(self, *args, customer_type, **kwargs):
        super().__init__(*args, **kwargs)
        self.customer_type = customer_type
        is_business = customer_type == Order.CustomerType.BUSINESS
        for field in PRIVATE_FIELDS if is_business else BUSINESS_FIELDS:
            self.fields.pop(field)
        for field in ("billing_company_name", "billing_vat_number") if is_business else (
            "billing_first_name", "billing_last_name",
        ):
            self.fields[field].required = True

    @property
    def shipping_fields(self):
        return [self[field] for field in SHIPPING_FIELDS]

    @property
    def billing_fields(self):
        return [self[field] for field in (*PRIVATE_FIELDS, *BUSINESS_FIELDS, *BILLING_ADDRESS_FIELDS) if field in self.fields]

    def clean(self):
        data = super().clean()
        if self.customer_type == Order.CustomerType.PRIVATE and str(data.get("billing_country", "")) == "IT":
            if not data.get("billing_tax_id"):
                self.add_error("billing_tax_id", _("Inserisci il codice fiscale per la fatturazione in Italia."))
        return data


class ShippingMethodForm(forms.Form):
    method = forms.ChoiceField(label=_("Metodo di spedizione"), widget=forms.RadioSelect)

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].choices = choices
