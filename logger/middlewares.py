from contextvars import ContextVar
from inspect import unwrap

from django.core.exceptions import BadRequest, PermissionDenied, SuspiciousOperation
from django.http import Http404

from django.utils.deprecation import MiddlewareMixin

_current_request = ContextVar("logger_current_request", default=None)


def get_current_user():
    """Restituisce l’ID dell’utente autenticato nella richiesta corrente, oppure None."""
    request = _current_request.get()
    user = getattr(request, "user", None)
    return user.pk if user is not None and user.is_authenticated else None


class CurrentUserMiddleware:
    def __init__(self, get_response):
        """Memorizza il gestore successivo nella catena dei middleware."""
        self.get_response = get_response

    def __call__(self, request):
        """Rende la richiesta disponibile al logger durante l’elaborazione e restituisce la risposta."""
        token = _current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            _current_request.reset(token)


class ErrorMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        """Registra l’eccezione della vista prima che Django produca la risposta."""
        from .utils import log_view_exception

        expected = isinstance(exception, (Http404, PermissionDenied, BadRequest, SuspiciousOperation))
        log_view_exception(request, exception, level=3 if expected else 4)
        request._view_exception_logged = True

    def process_response(self, request, response):
        """Registra anche le risposte HTTP di errore restituite senza un’eccezione."""
        from .utils import add_log

        if response.status_code < 400 or getattr(request, "_view_exception_logged", False):
            return response

        match = getattr(request, "resolver_match", None)
        callback = match.func if match else None
        view = getattr(callback, "view_class", None) or unwrap(callback)
        name = f"{view.__module__}.{view.__qualname__}" if hasattr(view, "__qualname__") else "richiesta senza vista"
        add_log(
            level=4 if response.status_code >= 500 else 3,
            request=request,
            custom_message=f"HTTP {response.status_code} in {name}",
        )
        return response
