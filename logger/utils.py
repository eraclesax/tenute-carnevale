import logging

from django.conf import settings
from django.db import transaction

from config.geoip import parse_ip

from .models import Logger, LoggerMessage, REV_LOGGER_LEVEL, WebRequest

fallback_logger = logging.getLogger(__name__)


def add_log(level, message=None, user=None, custom_message=None, request=None, exception=None):
    """Salva un log con livello e dettagli facoltativi. Restituisce il record creato o None se non registrato."""
    if level < REV_LOGGER_LEVEL.get(settings.CLOG_LEVEL, REV_LOGGER_LEVEL["INFO"]):
        return None
    try:
        with transaction.atomic():
            fields = {
                "level": level,
                "custom_message": custom_message,
                "exception": exception,
            }
            if user is not None and user.is_authenticated:
                fields["user"] = user
            if message is not None:
                fields["message"] = LoggerMessage.objects.filter(pk=message).first()
            if request is not None:
                fields["web_request"] = save_request_metadata(request)
            return Logger.objects.create(**fields)
    except Exception:
        fallback_logger.error("Impossibile scrivere nel registro applicativo.")
        return None


def save_request_metadata(request):
    """Estrae i metadati della richiesta HTTP e restituisce il record WebRequest salvato."""
    address = parse_ip(getattr(request, "client_ip", request.META.get("REMOTE_ADDR")))
    remote_addr = str(address) if address is not None else None
    match = getattr(request, "resolver_match", None)
    route = (match.route if match else "") or ""
    user = getattr(request, "user", None)
    return WebRequest.objects.create(
        host=request.get_host()[:1000],
        path=route[:1000],
        method=request.method[:50],
        uri=route[:2000],
        remote_addr=remote_addr,
        meta="{}",
        is_secure=request.is_secure(),
        is_ajax=request.headers.get("x-requested-with") == "XMLHttpRequest",
        user=user if user is not None and user.is_authenticated else None,
    )
