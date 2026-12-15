from pathlib import PurePosixPath
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.staticfiles import finders
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe
from django.utils.translation import get_language_from_path, override
from django.views.i18n import set_language
from django.utils.translation import gettext as _

from mail.notifications import store_notification_email
from mail.utils import deliver_mail

from .forms import ContactForm
from .models import Certificate


GOOGLE_VERIFICATION_FILENAME = "googled9718d6064345d5f.html"


@require_safe
def google_site_verification(request):
    """Serve il file pubblico di verifica di Search Console all’URL esatto."""
    filename = finders.find(f"site/{GOOGLE_VERIFICATION_FILENAME}")
    if filename is None:
        raise Http404
    return FileResponse(open(filename, "rb"), content_type="text/html")


@require_safe
def certificates(request):
    return render(request, "pages/certificates.html", {"certificates": Certificate.objects.filter(active=True)})


@never_cache
@require_safe
def certificate_download(request, pk):
    certificate = get_object_or_404(Certificate, pk=pk, active=True)
    try:
        document = certificate.file.open("rb")
    except FileNotFoundError as exc:
        raise Http404 from exc
    return FileResponse(
        document, as_attachment=True, filename=PurePosixPath(certificate.file.name).name,
        content_type="application/pdf",
    )


def contact(request):
    form = ContactForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        recipient = store_notification_email()
        if not recipient:
            form.add_error(None, _("Il modulo di contatto è temporaneamente indisponibile. Riprova più tardi."))
        else:
            data = form.cleaned_data
            message = deliver_mail(
                "Contatto dal sito Tenute Carnevale",
                f"{data['name']}\n{data['email']}\n\n{data['message']}",
                [recipient], reply_to=data["email"],
            )
            if message.sent:
                messages.success(request, _("Grazie per averci scritto."))
            else:
                messages.warning(request, _("Il messaggio è stato salvato. L’invio è in attesa di un nuovo tentativo."))
            return redirect("pages:contact")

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
