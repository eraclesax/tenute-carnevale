from django import forms
from django.utils.translation import gettext_lazy as _
from django_countries.fields import CountryField

from config.forms import PublicPhotoField

from .models import Recensione


class QuantityForm(forms.Form):
    quantity = forms.IntegerField(label=_("Quantità"), min_value=1, max_value=999, initial=1)


class RecensioneForm(forms.ModelForm):
    foto = PublicPhotoField(label=_("Foto"), required=False)

    class Meta:
        model = Recensione
        fields = ("nome_utente", "email", "rating", "descrizione", "foto")
        labels = {"nome_utente": _("Nome utente"), "descrizione": _("Descrizione"), "rating": _("Valutazione")}
        help_texts = {"email": _("L’indirizzo email non sarà pubblicato.")}


class CheckoutForm(forms.Form):
    recipient = forms.CharField(
        label=_("Nome e cognome"), max_length=150, widget=forms.TextInput(attrs={"autocomplete": "shipping name"}),
    )
    email = forms.EmailField(label=_("Email"), widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    street = forms.CharField(
        label=_("Indirizzo e numero civico"), max_length=200,
        widget=forms.TextInput(attrs={"autocomplete": "shipping address-line1"}),
    )
    city = forms.CharField(
        label=_("Città"), max_length=100, widget=forms.TextInput(attrs={"autocomplete": "shipping address-level2"}),
    )
    postal_code = forms.CharField(
        label=_("Codice postale"), max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "shipping postal-code"}),
    )
    country = CountryField().formfield(
        label=_("Paese di spedizione"), widget=forms.Select(attrs={"autocomplete": "shipping country"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].required = True
