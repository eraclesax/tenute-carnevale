from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class Confezione(models.Model):
    nome = models.CharField(max_length=150)
    prodotto = models.ForeignKey("shop.Product", on_delete=models.PROTECT, related_name="confezioni")
    disponibile = models.BooleanField(default=False)
    costo = models.DecimalField("costo in EUR", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    altezza = models.DecimalField("altezza in cm", max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    larghezza = models.DecimalField("larghezza in cm", max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    lunghezza = models.DecimalField("lunghezza in cm", max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    peso = models.DecimalField("peso in kg", max_digits=8, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])

    class Meta:
        ordering = ("nome", "pk")
        verbose_name = "confezione"
        verbose_name_plural = "confezioni"
        constraints = [
            models.CheckConstraint(condition=models.Q(costo__gte=0), name="confezione_costo_nonnegativo"),
            models.CheckConstraint(
                condition=models.Q(altezza__gt=0, larghezza__gt=0, lunghezza__gt=0, peso__gt=0),
                name="confezione_misure_positive",
            ),
        ]

    def __str__(self):
        return self.nome
