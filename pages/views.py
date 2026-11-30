from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from .forms import ContactForm


def contact(request):
    form = ContactForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        message = EmailMessage(
            subject="Contatto dal sito Tenute Carnevale",
            body=f"{data['name']}\n{data['email']}\n\n{data['message']}",
            to=[settings.CONTACT_EMAIL],
            reply_to=[data["email"]],
        )
        if message.send(fail_silently=True) == 1:
            messages.success(request, _("Grazie per averci scritto."))
            return redirect("pages:contact")
        form.add_error(None, _("Invio non riuscito. Riprova o contattaci via email."))
    return render(request, "pages/contatti.html", {"form": form})
