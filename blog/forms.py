from django import forms

from config.forms import PublicPhotoField

from .models import Commento


class CommentoForm(forms.ModelForm):
    foto = PublicPhotoField(required=False)

    class Meta:
        model = Commento
        fields = ("nome_utente", "email", "descrizione", "foto")
        help_texts = {"email": "L’indirizzo email non sarà pubblicato."}
