import logging
from datetime import timedelta

import stripe
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from shop.models import StripeCheckoutDraft
from shop.stripe_checkout import CHECKOUT_DURATION, reconcile_stale_draft

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Riconcilia le prenotazioni Stripe scadute che attendono ancora un webhook."

    def handle(self, *args, **options):
        cutoff = timezone.now() - CHECKOUT_DURATION - timedelta(minutes=5)
        drafts = StripeCheckoutDraft.objects.filter(created_at__lt=cutoff, closed_at__isnull=True)
        if not settings.STRIPE_SECRET_KEY and drafts.exists():
            raise CommandError("Configura STRIPE_SECRET_KEY per riconciliare le bozze.")
        failures = 0
        for draft in drafts.iterator():
            try:
                reconcile_stale_draft(draft)
            except stripe.StripeError as exc:
                logger.warning("Riconciliazione bozza Stripe %s rimandata (%s).", draft.reference, type(exc).__name__)
                failures += 1
        if failures:
            raise CommandError(f"Riconciliazione Stripe da riprovare per {failures} bozze.")
