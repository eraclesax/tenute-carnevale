from django import forms
from django.utils.translation import gettext_lazy as _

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
