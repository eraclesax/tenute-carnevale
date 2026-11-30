from contextvars import ContextVar
from traceback import extract_tb
from pathlib import Path

from django.utils.deprecation import MiddlewareMixin

_current_request = ContextVar("logger_current_request", default=None)


def get_current_user():
    request = _current_request.get()
    user = getattr(request, "user", None)
    return user.pk if user is not None and user.is_authenticated else None


class CurrentUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            _current_request.reset(token)


class ErrorMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        from .utils import add_log

        stack = "\n".join(
            f"{Path(frame.filename).name}:{frame.lineno} in {frame.name}"
            for frame in extract_tb(exception.__traceback__)
        )
        add_log(
            level=4, request=request,
            custom_message=f"{type(exception).__name__}: errore durante la richiesta",
            exception=stack,
        )
