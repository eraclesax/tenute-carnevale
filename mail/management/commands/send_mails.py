from django.core.management.base import BaseCommand

from mail.utils import send_msgs


class Command(BaseCommand):
    help = "Riprova l’invio delle email in coda."

    def handle(self, *args, **options):
        """Riprova l’invio delle email in coda e scrive i conteggi sullo standard output del comando."""
        sent, failed = send_msgs()
        self.stdout.write(f"Inviate: {sent}. Non inviate: {failed}.")
