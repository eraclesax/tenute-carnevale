from django import forms
from django.utils.translation import gettext_lazy as _

from config.forms import PublicPhotoField

from .models import Commento, Topic


class CommentoForm(forms.ModelForm):
    foto = PublicPhotoField(label=_("Foto"), required=False)

    class Meta:
        model = Commento
        fields = ("nome_utente", "email", "descrizione", "foto")
        labels = {"nome_utente": _("Nome utente"), "descrizione": _("Commento")}
        help_texts = {"email": _("L’indirizzo email non sarà pubblicato.")}

class PostFilterForm(forms.Form):
    topic = forms.ModelChoiceField(
        queryset=Topic.objects.all(), to_field_name="slug", required=False,
        label=_("Argomento"), empty_label=_("Tutti gli argomenti"),
    )
    date = forms.DateField(
        label=_("Data di pubblicazione"), required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
    )
