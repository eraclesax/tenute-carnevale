from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from product_packaging.ecoparcel import EcoparcelError, delete_draft
from shop.models import EcoparcelDraft


class Command(BaseCommand):
    help = "Elimina le bozze Ecoparcel del checkout inutilizzate da almeno 24 ore."

    def handle(self, *args, **options):
        """Elimina le bozze inattive senza ordine e lascia in coda quelle con errori API."""
        cutoff = timezone.now() - timedelta(hours=24)
        candidates = EcoparcelDraft.objects.filter(retained=False, order__isnull=True, updated_at__lt=cutoff)
        removed = failed = 0
        for pk in list(candidates.values_list("pk", flat=True)):
            with transaction.atomic():
                draft = candidates.select_for_update().filter(pk=pk).first()
                if draft is None:
                    continue
                try:
                    if draft.remote_id:
                        delete_draft(draft.remote_id)
                except EcoparcelError:
                    failed += 1
                    self.stderr.write(f"Bozza TC-WEB-{draft.pk}: eliminazione Ecoparcel non confermata.")
                    continue
                draft.delete()
                removed += 1
        self.stdout.write(f"Bozze rimosse: {removed}")
        if failed:
            raise CommandError(f"Bozze ancora da rimuovere: {failed}")
