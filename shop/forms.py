from django import forms

from config.forms import PublicPhotoField

from .models import Recensione


class QuantityForm(forms.Form):
    quantity = forms.IntegerField(label="Quantità", min_value=1, max_value=999, initial=1)


class RecensioneForm(forms.ModelForm):
    foto = PublicPhotoField(required=False)

    class Meta:
        model = Recensione
        fields = ("nome_utente", "email", "rating", "descrizione", "foto")
        help_texts = {"email": "L’indirizzo email non sarà pubblicato."}
