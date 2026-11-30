from django import forms


class ContactForm(forms.Form):
    name = forms.CharField(label="Nome", max_length=150)
    email = forms.EmailField(label="Email")
    message = forms.CharField(label="Messaggio", max_length=5000, widget=forms.Textarea)
