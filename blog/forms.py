from django import forms
from django.utils.translation import gettext_lazy as _

from config.forms import PublicPhotoField

from .models import Commento


class CommentoForm(forms.ModelForm):
    foto = PublicPhotoField(label=_("Foto"), required=False)

    class Meta:
        model = Commento
        fields = ("nome_utente", "email", "descrizione", "foto")
        labels = {"nome_utente": _("Nome utente"), "descrizione": _("Commento")}
        help_texts = {"email": _("L’indirizzo email non sarà pubblicato.")}
