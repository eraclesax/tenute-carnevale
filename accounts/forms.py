from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.utils.translation import gettext_lazy as _

from .italian_addresses import clean_italian_address
from .models import SavedAddress, User
from .tax_code import is_valid_italian_tax_code


class SignInForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        identifier = self.fields["username"]
        identifier.label = _("Nome utente o email")
        identifier.max_length = max(identifier.max_length, User._meta.get_field("email").max_length)
        identifier.widget.attrs["maxlength"] = identifier.max_length

    def clean(self):
        identifier = self.cleaned_data.get("username")
        if identifier and "@" in identifier and not User.objects.filter(username=identifier).exists():
            usernames = list(User.objects.filter(email__iexact=identifier).values_list("username", flat=True)[:2])
            if len(usernames) == 1:
                self.cleaned_data["username"] = usernames[0]
        return super().clean()


class AdminSignInForm(SignInForm, AdminAuthenticationForm):
    """Accetta l’email e applica i requisiti di accesso dell’admin Django."""


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(label=_("Email"))

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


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
    customer_type = forms.ChoiceField(
        label=_("Tipo di acquisto"),
        choices=(("private", _("Privato")), ("business", _("Azienda"))),
        widget=forms.RadioSelect,
    )
    separate_billing = forms.BooleanField(
        label=_("Indirizzo di fatturazione diverso da indirizzo di spedizione"), required=False,
    )

    class Meta:
        fields = ADDRESS_FIELDS
        labels = {
            f"{prefix}_{field}": label for prefix in ("shipping", "billing") for field, label in ADDRESS_LABELS.items()
        } | {
            "email": _("Email"), "billing_tax_id": _("Codice fiscale"),
            "billing_company_name": _("Denominazione"), "billing_vat_number": _("Partita IVA"),
            "billing_recipient_code": _("Codice destinatario"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in SHIPPING_FIELDS:
            self.fields[field].required = field != "shipping_address_line_2"
        self.fields["shipping_region"].required = False
        for field in (*BILLING_ADDRESS_FIELDS, *BUSINESS_FIELDS, *PRIVATE_FIELDS):
            self.fields[field].required = False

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
        clean_italian_address(self, data, "shipping")
        required = ["shipping_region"]
        if data.get("separate_billing"):
            clean_italian_address(self, data, "billing")
            required.extend(field for field in BILLING_ADDRESS_FIELDS if field != "billing_address_line_2")
        else:
            for field in BILLING_ADDRESS_FIELDS:
                shipping_field = "shipping_" + field.removeprefix("billing_")
                if shipping_field in data:
                    data[field] = data[shipping_field]

        italian_billing = str(data.get("billing_country", "")) == "IT"
        if data.get("customer_type") == "business":
            required.extend(("billing_company_name", "billing_vat_number"))
            if italian_billing:
                required.append("billing_recipient_code")
        elif data.get("customer_type") == "private":
            required.extend(("billing_first_name", "billing_last_name"))
            if italian_billing:
                required.append("billing_tax_id")
                tax_code = data.get("billing_tax_id", "").upper()
                if tax_code:
                    if is_valid_italian_tax_code(tax_code):
                        data["billing_tax_id"] = tax_code
                    else:
                        self.add_error("billing_tax_id", _("Inserisci un codice fiscale italiano valido."))
        for field in required:
            if not data.get(field) and field not in self.errors:
                self.add_error(field, _("Questo campo è obbligatorio."))
        return data


class SavedAddressForm(AddressDetailsForm):
    class Meta(AddressDetailsForm.Meta):
        model = SavedAddress
        fields = ("label", "customer_type") + ADDRESS_FIELDS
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


class OrderRequestForm(forms.Form):
    message = forms.CharField(label=_("Messaggio"), max_length=2000, widget=forms.Textarea(attrs={"rows": 4}))
