from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Coalesce
from django_countries import Countries
from django_countries.fields import CountryField

from .postcodes import normalize_postcode, parse_postcodes
from .tariff_formula import evaluate_formula, validate_formula


class Confezione(models.Model):
    nome = models.CharField(max_length=150)
    prodotti = models.ManyToManyField("shop.Product", related_name="confezioni", verbose_name="prodotti compatibili")
    capacita = models.PositiveIntegerField("posti per confezione", default=1, validators=[MinValueValidator(1)])
    costo_riempitivo = models.DecimalField(
        "costo netto riempitivo per posto vuoto", max_digits=10, decimal_places=2, default=0,
        validators=[MinValueValidator(0)],
    )
    disponibile = models.BooleanField(default=False)
    stock_quantity = models.PositiveIntegerField("quantità in magazzino", default=0)
    costo = models.DecimalField("costo netto in EUR", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    vat_rate = models.DecimalField(
        "aliquota IVA (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Aliquota applicata al costo netto della confezione e del suo riempitivo.",
    )
    altezza = models.PositiveIntegerField("altezza in cm", validators=[MinValueValidator(1)])
    larghezza = models.PositiveIntegerField("larghezza in cm", validators=[MinValueValidator(1)])
    lunghezza = models.PositiveIntegerField("lunghezza in cm", validators=[MinValueValidator(1)])
    peso = models.DecimalField("peso in kg", max_digits=8, decimal_places=3, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ("nome", "pk")
        verbose_name = "confezione"
        verbose_name_plural = "confezioni"
        constraints = [
            models.CheckConstraint(condition=models.Q(vat_rate__range=(0, 100)), name="package_valid_vat_rate"),
            models.CheckConstraint(condition=models.Q(costo__gte=0), name="confezione_costo_nonnegativo"),
            models.CheckConstraint(
                condition=models.Q(capacita__gte=1, costo_riempitivo__gte=0),
                name="confezione_capacita_e_riempitivo_validi",
            ),
            models.CheckConstraint(
                condition=models.Q(altezza__gt=0, larghezza__gt=0, lunghezza__gt=0, peso__gte=0),
                name="confezione_misure_positive",
            ),
        ]

    def __str__(self):
        return self.nome


class ZonaSpedizione(models.Model):
    nome = models.CharField(max_length=120, unique=True)

    cap_inclusi = models.TextField(
        "CAP inclusi", blank=True,
        help_text="La zona vale solo per questi CAP. Incolla un elenco con un codice per riga, oppure usa virgole o punti e virgola.",
    )
    cap_esclusi = models.TextField(
        "CAP esclusi", blank=True,
        help_text="La zona vale per tutti i CAP tranne questi. Compila un solo elenco. Lascia entrambi vuoti per includere tutti i CAP.",
    )

    class Meta:
        verbose_name = "zona di spedizione"
        verbose_name_plural = "zone di spedizione"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cap_inclusi="") | models.Q(cap_esclusi=""), name="zona_un_solo_elenco_cap",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        for field in ("cap_inclusi", "cap_esclusi"):
            try:
                setattr(self, field, "\n".join(sorted(parse_postcodes(getattr(self, field)))))
            except ValidationError as exc:
                errors[field] = exc
        if self.cap_inclusi and self.cap_esclusi and not errors:
            errors["cap_esclusi"] = "Compila solo uno tra CAP inclusi e CAP esclusi."
        if errors:
            raise ValidationError(errors)

    def covers_postcode(self, postcode):
        """Verifica il CAP all’interno dei paesi già assegnati alla zona."""
        code = normalize_postcode(postcode)
        if self.cap_inclusi:
            return code in parse_postcodes(self.cap_inclusi)
        if self.cap_esclusi:
            return bool(code) and code not in parse_postcodes(self.cap_esclusi)
        return True

    def __str__(self):
        return self.nome


ALL_SHIPPING_COUNTRIES = "ZZ"


class ShippingCountries(Countries):
    override = {ALL_SHIPPING_COUNTRIES: "Tutti i paesi"}
    first = (ALL_SHIPPING_COUNTRIES,)


class PaeseZonaSpedizione(models.Model):
    paese = CountryField(countries=ShippingCountries)
    zona = models.ForeignKey(ZonaSpedizione, on_delete=models.PROTECT, related_name="paesi")

    class Meta:
        verbose_name = "paese della zona di spedizione"
        verbose_name_plural = "paesi delle zone di spedizione"
        constraints = [
            models.UniqueConstraint(fields=("paese", "zona"), name="paese_unico_nella_zona"),
        ]


class ServizioSpedizione(models.Model):
    corriere = models.CharField(max_length=120)
    nome = models.CharField(max_length=120)
    prodotti_ammessi = models.ManyToManyField(
        "shop.Product", blank=True, related_name="servizi_spedizione", verbose_name="prodotti ammessi",
        help_text="Lascia vuoto per consentire tutti i prodotti.",
    )
    ecoparcel_live_rates = models.BooleanField(
        "preventivo Ecoparcel", default=False,
        help_text="Usa il prezzo di una bozza Ecoparcel per tutti i colli. Compila i prodotti ammessi.",
    )
    ecoparcel_transportation_type = models.CharField(
        "modalità Ecoparcel", max_length=20, default="locker_to_door",
        choices=(("locker_to_door", "Punto di deposito → domicilio"), ("door_to_door", "Domicilio → domicilio")),
    )
    ecoparcel_package_type = models.CharField(
        "tipo di collo Ecoparcel", max_length=10, default="parcel",
        choices=(("parcel", "Pacco"), ("pallet", "Pallet")),
    )
    ecoparcel_additional_protection = models.BooleanField("protezione aggiuntiva Ecoparcel", default=False)
    ecoparcel_flexible_cancellation = models.BooleanField("annullamento flessibile Ecoparcel", default=False)
    ecoparcel_supplier_vat_rate = models.DecimalField(
        "aliquota IVA già inclusa nel totale Ecoparcel (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Lascia 0 se Ecoparcel fattura senza IVA. Valorizza solo se l’IVA del fornitore è uniforme sull’intero preventivo.",
    )
    attivo = models.BooleanField(default=False)
    permette_contrassegno = models.BooleanField("Contrassegno in contanti", default=False)
    contrassegno_carta = models.BooleanField("Contrassegno con carta", default=False)
    contrassegno_assegno = models.BooleanField("Contrassegno con assegno", default=False)
    coefficiente_pesovolumetrico = models.DecimalField(
        "coefficiente di peso volumetrico (cm³/kg)", max_digits=12, decimal_places=3, null=True, blank=True,
        help_text="Se vuoto o zero, il calcolo del peso volumetrico e il relativo limite non si applicano.",
        validators=[MinValueValidator(0)],
    )
    fuel_surcharge = models.DecimalField(
        "supplemento carburante (%)", max_digits=6, decimal_places=2, default=0,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        verbose_name = "servizio di spedizione"
        verbose_name_plural = "servizi di spedizione"
        constraints = [
            models.CheckConstraint(condition=models.Q(ecoparcel_supplier_vat_rate__range=(0, 100)), name="ecoparcel_valid_supplier_vat"),
            models.UniqueConstraint(fields=("corriere", "nome"), name="servizio_unico_per_corriere"),
            models.CheckConstraint(
                condition=(
                    (models.Q(coefficiente_pesovolumetrico__gte=0) | models.Q(coefficiente_pesovolumetrico__isnull=True))
                    & models.Q(fuel_surcharge__gte=0)
                ),
                name="servizio_coefficiente_e_carburante_validi",
            ),
        ]

    def __str__(self):
        return f"{self.corriere} · {self.nome}"


class TariffaSpedizione(models.Model):
    servizio = models.ForeignKey(ServizioSpedizione, on_delete=models.PROTECT, related_name="tariffe")
    zona = models.ForeignKey(ZonaSpedizione, on_delete=models.PROTECT, related_name="tariffe")
    fino_a_kg = models.DecimalField(
        "limite di peso (kg)", max_digits=8, decimal_places=3, null=True, blank=True,
        help_text="Lascia vuoto per non applicare un limite di peso. Il valore indicato è escluso.",
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    fino_a_cm3 = models.DecimalField(
        "limite di volume (cm³)", max_digits=16, decimal_places=6, null=True, blank=True,
        help_text="Lascia vuoto per non applicare un limite di volume. Il valore indicato è escluso.",
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    pesovolumetrico_min = models.DecimalField(
        "peso volumetrico minimo (kg)", max_digits=8, decimal_places=3, null=True, blank=True,
        help_text="Estremo incluso. Lascia vuoto per partire da zero.",
        validators=[MinValueValidator(0)],
    )
    pesovolumetrico_max = models.DecimalField(
        "peso volumetrico massimo (kg)", max_digits=8, decimal_places=3, null=True, blank=True,
        help_text="Estremo incluso. Lascia vuoto per non applicare un massimo.",
        validators=[MinValueValidator(0)],
    )
    formula_importo = models.CharField(
        "formula della tariffa netta in EUR", max_length=255, blank=True,
        help_text=(
            "Importo IVA esclusa. Usa +, -, *, / e parentesi. "
            "p = peso in kg, v = volume in cm³, pv = peso volumetrico in kg. "
            "Senza coefficiente, pv coincide con p. Usa il punto per i decimali. "
            "Esempi: 100 + pv * 25 oppure 9.50. Per Ecoparcel lascia vuoto."
        ),
        validators=[validate_formula],
    )

    class Meta:
        ordering = ("servizio", "zona", "fino_a_kg")
        verbose_name = "tariffa di spedizione"
        verbose_name_plural = "tariffe di spedizione"
        constraints = [
            models.UniqueConstraint(
                "servizio", "zona",
                Coalesce("fino_a_kg", Decimal("0")),
                Coalesce("fino_a_cm3", Decimal("0")),
                Coalesce("pesovolumetrico_min", Decimal("0")),
                Coalesce("pesovolumetrico_max", Decimal("-1")),
                name="tariffa_unica_per_limiti",
            ),
            models.CheckConstraint(
                condition=models.Q(fino_a_kg__gt=0) | models.Q(fino_a_kg__isnull=True),
                name="tariffa_spedizione_valida",
            ),
            models.CheckConstraint(
                condition=(
                    (models.Q(fino_a_cm3__gt=0) | models.Q(fino_a_cm3__isnull=True))
                    & (models.Q(pesovolumetrico_min__gte=0) | models.Q(pesovolumetrico_min__isnull=True))
                    & (models.Q(pesovolumetrico_max__gte=0) | models.Q(pesovolumetrico_max__isnull=True))
                    & (
                        models.Q(pesovolumetrico_max__gte=models.F("pesovolumetrico_min"))
                        | models.Q(pesovolumetrico_max__isnull=True)
                        | models.Q(pesovolumetrico_min__isnull=True)
                    )
                ),
                name="tariffa_limiti_volumetrici_validi",
            ),
        ]

    def clean(self):
        super().clean()
        service = getattr(self, "servizio", None)
        errors = {}
        if service is not None and not service.ecoparcel_live_rates and not self.formula_importo:
            errors["formula_importo"] = "Inserisci la formula della tariffa per il servizio manuale."
        if self.pesovolumetrico_min is not None and self.pesovolumetrico_max is not None:
            if self.pesovolumetrico_min > self.pesovolumetrico_max:
                errors["pesovolumetrico_max"] = "Il massimo deve essere maggiore o uguale al minimo."
        if errors:
            raise ValidationError(errors)

    def importo_con_carburante(self, *, peso, volume, peso_volumetrico):
        """Calcola la tariffa netta della spedizione con il supplemento carburante."""
        base = evaluate_formula(self.formula_importo, p=peso, v=volume, pv=peso_volumetrico)
        return base * (1 + self.servizio.fuel_surcharge / Decimal("100"))
