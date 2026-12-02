from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from shop.ecoparcel_drafts import remove_unused_drafts
from shop.models import EcoparcelDraft, Order


class Command(BaseCommand):
    help = "Elimina le bozze alternative di ordini ricevuti e quelle inattive da almeno 24 ore."

    def handle(self, *args, **options):
        """Riprova la pulizia delle alternative e rimuove le bozze di checkout abbandonati."""
        cutoff = timezone.now() - timedelta(hours=24)
        order_exists = Exists(Order.objects.filter(reference=OuterRef("checkout_reference")))
        candidates = EcoparcelDraft.objects.filter(Q(updated_at__lt=cutoff) | Q(order_exists))
        removed, failed = remove_unused_drafts(candidates)
        self.stdout.write(f"Bozze rimosse: {removed}")
        if failed:
            raise CommandError(f"Bozze ancora da rimuovere: {failed}")
