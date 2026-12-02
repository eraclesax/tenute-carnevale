from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.utils.translation import gettext_lazy as _

from .italian_addresses import clean_italian_address
from .models import AddressDetails, SavedAddress, User


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(label=_("Email"))

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class CustomerTypeForm(forms.Form):
    customer_type = forms.ChoiceField(
        label=_("Tipo di acquisto"),
        choices=(("private", _("Privato")), ("business", _("Azienda"))),
        widget=forms.RadioSelect,
    )


SHIPPING_FIELDS = (
    "shipping_country", "shipping_postal_code", "shipping_city", "shipping_region",
    "shipping_first_name", "shipping_last_name", "shipping_address_line_1", "shipping_address_line_2",
)
BILLING_ADDRESS_FIELDS = (
    "billing_country", "billing_postal_code", "billing_city", "billing_region",
    "billing_address_line_1", "billing_address_line_2",
)
PRIVATE_FIELDS = ("billing_first_name", "billing_last_name", "billing_tax_id")
BUSINESS_FIELDS = ("billing_company_name", "billing_vat_number", "billing_recipient_code")
ADDRESS_FIELDS = SHIPPING_FIELDS + BILLING_ADDRESS_FIELDS + PRIVATE_FIELDS + BUSINESS_FIELDS
ADDRESS_LABELS = {
    "first_name": _("Nome"), "last_name": _("Cognome"),
    "address_line_1": _("Indirizzo e numero civico"), "address_line_2": _("Complemento indirizzo"),
    "city": _("Città/Località"), "postal_code": _("Codice postale"),
    "region": _("Regione o provincia"), "country": _("Paese"),
}


class AddressDetailsForm(forms.ModelForm):
    class Meta:
        fields = ADDRESS_FIELDS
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
        self.instance.customer_type = customer_type
        is_business = customer_type == AddressDetails.CustomerType.BUSINESS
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
        clean_italian_address(self, data, "shipping")
        clean_italian_address(self, data, "billing")
        if self.customer_type == AddressDetails.CustomerType.PRIVATE and str(data.get("billing_country", "")) == "IT":
            if not data.get("billing_tax_id"):
                self.add_error("billing_tax_id", _("Inserisci il codice fiscale per la fatturazione in Italia."))
        return data



class SavedAddressForm(AddressDetailsForm):
    class Meta(AddressDetailsForm.Meta):
        model = SavedAddress
        fields = ("label",) + ADDRESS_FIELDS
        labels = {**AddressDetailsForm.Meta.labels, "label": _("Nome dell’indirizzo")}


class AccountProfileForm(forms.ModelForm):
    current_password = forms.CharField(label=_("Password attuale"), required=False, widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")
        labels = {"first_name": _("Nome"), "last_name": _("Cognome"), "email": _("Email")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"]
        if email != self.instance.email and not self.instance.check_password(self.data.get("current_password", "")):
            raise forms.ValidationError(_("Inserisci la password attuale per cambiare l’email."))
        return email
