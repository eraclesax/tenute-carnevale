from urllib.parse import urljoin

from django import template
from django.conf import settings
from django.templatetags.static import static


register = template.Library()


def mail_logo_url():
    """Restituisce l’URL assoluto del logo PNG usato nelle email."""
    return urljoin(settings.FULL_URL, static("site/photos/tenute-carnevale-email.png"))


@register.simple_tag
def mail_brand():
    """Restituisce i riferimenti aziendali per i template email."""
    return {"site": settings.FULL_URL, "logo": mail_logo_url(), "contact": settings.CONTACT_EMAIL}
