import logging
from pathlib import Path
from traceback import TracebackException

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.db import transaction

from config.geoip import parse_ip

from .models import Logger, LoggerMessage, REV_LOGGER_LEVEL, WebRequest

fallback_logger = logging.getLogger(__name__)
PUBLIC_SLUG_ROUTES = {
    "blog:detail", "blog:like", "blog:share", "shop:category", "shop:product",
    "shop:add_catalog_product", "shop:like_product", "shop:share_product",
}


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
            log = Logger.objects.create(**fields)
            if request is not None and level >= REV_LOGGER_LEVEL["WARNING"]:
                from mail.notifications import notify_request_error

                transaction.on_commit(lambda: notify_request_error(log), robust=True)
            return log
    except Exception:
        fallback_logger.error("Impossibile scrivere nel registro applicativo.")
        return None


def log_view_exception(request, exception, *, level=4):
    """Registra il punto d’origine e il traceback completo, senza acquisire le variabili locali."""
    application_name = None
    name = type(exception).__name__
    tb = exception.__traceback__
    while tb is not None:
        frame = tb.tb_frame
        code = frame.f_code
        module = frame.f_globals.get("__name__", "")
        name = f"{module}.{code.co_qualname}" if module else code.co_qualname
        path = Path(code.co_filename)
        if path.is_relative_to(settings.BASE_DIR):
            relative = path.relative_to(settings.BASE_DIR)
            if relative.parts[0] == module.partition(".")[0]:
                application_name = name
        tb = tb.tb_next

    return add_log(
        level=level,
        request=request,
        custom_message=f"Exception in {application_name or name} ({type(exception).__name__})",
        exception="".join(TracebackException.from_exception(exception, capture_locals=False).format()),
    )


def save_request_metadata(request, *, activity_status=None):
    """Estrae i metadati della richiesta HTTP e restituisce il record WebRequest salvato."""
    address = parse_ip(getattr(request, "client_ip", request.META.get("REMOTE_ADDR")))
    remote_addr = str(address) if address is not None else None
    match = getattr(request, "resolver_match", None)
    route = (match.route if match else "") or ""
    if activity_status is not None and match.view_name in PUBLIC_SLUG_ROUTES:
        route = route.replace("<slug:slug>", match.kwargs["slug"])

    user = getattr(request, "user", None)
    try:
        host = request.get_host()[:1000]
    except DisallowedHost:
        host = ""
    return WebRequest.objects.create(
        host=host,
        is_activity=activity_status is not None,
        status_code=activity_status,
        path=route[:1000],
        method=request.method[:50],
        uri=route[:2000],
        remote_addr=remote_addr,
        ip_country=getattr(request, "client_ip_country_code", None) or "",
        ip_region=(getattr(request, "client_ip_region", None) or "")[:150],
        meta="{}",
        is_secure=request.is_secure(),
        is_ajax=request.headers.get("x-requested-with") == "XMLHttpRequest",
        user=user if user is not None and user.is_authenticated else None,
    )
