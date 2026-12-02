from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import Mail
from .templatetags.mail_brand import mail_logo_url


@staff_member_required
@never_cache
@require_safe
def render_mail(request, uuid):
    if not (request.user.has_perm("mail.view_mail") or request.user.has_perm("mail.change_mail")):
        raise PermissionDenied
    message = get_object_or_404(Mail, uuid=uuid)
    response = HttpResponse(
        message.html_text or message.txt_text or "",
        content_type="text/html" if message.html_text else "text/plain; charset=utf-8",
    )
    logo_url = mail_logo_url()
    response["Content-Security-Policy"] = (
        f"sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data: {logo_url}"
    )
    return response
