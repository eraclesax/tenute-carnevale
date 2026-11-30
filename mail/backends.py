from copy import copy

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend


class DebugEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        """Configura il trasporto email con le opzioni ricevute e la politica di gestione degli errori."""
        super().__init__(fail_silently=fail_silently)
        self.transport = get_connection(
            backend=settings.EMAIL_TRANSPORT_BACKEND, fail_silently=fail_silently, **kwargs,
        )

    def open(self):
        """Apre il trasporto configurato e ne restituisce il risultato."""
        return self.transport.open()

    def close(self):
        """Chiude il trasporto configurato e ne restituisce il risultato."""
        return self.transport.close()

    def send_messages(self, email_messages):
        """Reindirizza le email al destinatario di debug e restituisce il numero di messaggi inviati dal trasporto."""
        redirected = []
        for message in email_messages or ():
            if not message.recipients():
                continue
            safe_message = copy(message)
            safe_message.to = [settings.DEBUG_EMAIL_RECIPIENT]
            safe_message.cc = []
            safe_message.bcc = []
            safe_message.extra_headers = {
                name: value for name, value in message.extra_headers.items()
                if name.lower() not in {"to", "cc", "bcc", "resent-to", "resent-cc", "resent-bcc"}
            }
            redirected.append(safe_message)
        return self.transport.send_messages(redirected)
