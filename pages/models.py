import re

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models


class Certificate(models.Model):
    title = models.CharField("titolo", max_length=200)
    description = models.TextField("descrizione")
    file = models.FileField("documento PDF", upload_to="certificates/", validators=[FileExtensionValidator(["pdf"])])
    uploaded_at = models.DateTimeField("data di caricamento", auto_now_add=True)
    active = models.BooleanField("attivo", default=True)

    class Meta:
        ordering = ("-uploaded_at", "-pk")
        verbose_name = "certificato"
        verbose_name_plural = "certificati"

    def __str__(self):
        return self.title

DEFAULT_BLOCKED_BOTS = "Baiduspider\nAhrefsBot\nMJ12bot\nBLEXBot\nDotBot\nSemrushBot\nYandexBot"


def validate_blocked_bots(value):
    """Verifica che ogni riga contenga soltanto il nome di un bot."""
    for line in value.splitlines():
        name = line.strip()
        if name and not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValidationError("Inserisci un nome di bot per riga, usando lettere, numeri, trattini o underscore.")


class RobotsSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    blocked_bots = models.TextField(
        "bot da bloccare", default=DEFAULT_BLOCKED_BOTS, blank=True,
        help_text="Inserisci un nome User-agent per riga, per esempio AhrefsBot. Lascia vuoto per rimuovere tutti i blocchi specifici.",
        validators=[validate_blocked_bots],
    )

    class Meta:
        verbose_name = "robots.txt"
        verbose_name_plural = "robots.txt"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="unique_robots_settings")]

    def __str__(self):
        return "robots.txt"
