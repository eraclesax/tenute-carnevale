from django import forms
from django.utils.translation import gettext_lazy as _


class ContactForm(forms.Form):
    name = forms.CharField(label=_("Nome"), max_length=150)
    email = forms.EmailField(label=_("Email"))
    message = forms.CharField(label=_("Messaggio"), max_length=5000, widget=forms.Textarea)
