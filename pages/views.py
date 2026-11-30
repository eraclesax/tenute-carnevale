from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.utils.translation import get_language_from_path, override
from django.views.i18n import set_language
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


def switch_language(request):
    next_url = request.POST.get("next", "")
    try:
        source_path = urlsplit(next_url).path
    except ValueError:
        source_path = ""
    source_language = get_language_from_path(source_path) or settings.LANGUAGE_CODE
    # Django resolves the return URL in the active language before reversing it.
    with override(source_language):
        return set_language(request)


@require_POST
def acknowledge_cookies(request):
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = reverse("pages:home")
    response = redirect(next_url)
    response.set_cookie(
        "cookie_notice", "1", max_age=180 * 24 * 60 * 60,
        httponly=True, samesite="Lax", secure=settings.SESSION_COOKIE_SECURE,
    )
    return response
