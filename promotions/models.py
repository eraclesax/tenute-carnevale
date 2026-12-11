from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


class ReferralCustomer(models.Model):
    name = models.CharField("nome e cognome", max_length=180)
    phone = models.CharField("telefono", max_length=40, blank=True)
    notes = models.TextField("note interne", blank=True)
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="account",
    )

    class Meta:
        ordering = ("name",)
        verbose_name = "cliente del passaparola"
        verbose_name_plural = "clienti del passaparola"

    def __str__(self):
        return self.name


class Promotion(models.Model):
    class Kind(models.TextChoices):
        AUTOMATIC = "automatic", "Automatica"
        COUPON = "coupon", "Con coupon"

    class Discount(models.TextChoices):
        PERCENT = "percent", "Percentuale"
        FIXED = "fixed", "Importo fisso in euro"

    class Theme(models.TextChoices):
        STANDARD = "standard", "Standard"
        CHRISTMAS = "christmas", "Natale"

    theme = models.CharField(
        "tema grafico", max_length=12, choices=Theme.choices, default=Theme.STANDARD,
        help_text="Personalizza l’aspetto della promozione nello shop, nel carrello e al checkout.",
    )
    name = models.CharField("nome", max_length=180)
    kind = models.CharField("tipo", choices=Kind.choices, max_length=12, default=Kind.AUTOMATIC)
    discount_type = models.CharField("sconto", choices=Discount.choices, max_length=8, default=Discount.PERCENT)
    value = models.DecimalField("valore", max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    starts_at = models.DateTimeField("inizio")
    ends_at = models.DateTimeField("fine")
    products = models.ManyToManyField("shop.Product", verbose_name="prodotti interessati")
    minimum_quantity = models.PositiveIntegerField("quantità minima", default=1, validators=[MinValueValidator(1)])
    message = models.TextField("testo promozionale", blank=True)
    image = models.ImageField("immagine promozionale", upload_to="promotions/", blank=True)
    active = models.BooleanField("attiva", default=False)

    class Meta:
        verbose_name = "promozione"
        verbose_name_plural = "promozioni"
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="promotion_valid_dates"),
            models.CheckConstraint(condition=models.Q(value__gt=0) & (~models.Q(discount_type="percent") | models.Q(value__lte=100)), name="promotion_valid_value"),
            models.CheckConstraint(condition=models.Q(minimum_quantity__gte=1), name="promotion_minimum_quantity"),
        ]

    def __str__(self):
        return self.name

    @classmethod
    def current(cls):
        """Restituisce le promozioni attive all’istante corrente."""
        now = timezone.now()
        return cls.objects.filter(active=True, starts_at__lte=now, ends_at__gt=now)


class Coupon(models.Model):
    promotion = models.ForeignKey(Promotion, on_delete=models.PROTECT, related_name="coupons", limit_choices_to={"kind": Promotion.Kind.COUPON})
    code = models.CharField("codice", max_length=40, unique=True, validators=[
        RegexValidator(r"^[A-Z0-9-]+$", "Usa lettere maiuscole, numeri e trattini."),
    ])
    owner = models.ForeignKey(ReferralCustomer, on_delete=models.PROTECT, null=True, blank=True, verbose_name="proprietario")
    max_uses = models.PositiveIntegerField("numero massimo di utilizzi", null=True, blank=True, validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "coupon"
        verbose_name_plural = "coupon"

    def __str__(self):
        return self.code

    def available_to(self, user):
        """Verifica il proprietario e conta gli ordini che impegnano un utilizzo."""
        if self.owner_id and user.is_authenticated and self.owner.account_id == user.pk:
            return False
        if self.max_uses is None:
            return True
        used = self.uses.exclude(order__status__in=("cancelled", "deleted")).count()
        reserved = self.stripecheckoutdraft_set.filter(closed_at__isnull=True).count()
        return used + reserved < self.max_uses


class CouponUse(models.Model):
    coupon = models.ForeignKey(Coupon, on_delete=models.PROTECT, related_name="uses")
    order = models.OneToOneField("shop.Order", on_delete=models.CASCADE, related_name="coupon_use")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "utilizzo coupon"
        verbose_name_plural = "utilizzi coupon"
