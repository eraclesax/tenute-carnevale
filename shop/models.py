import secrets
import string
import uuid
from decimal import Decimal

from django.conf import settings

from accounts.models import AddressDetails
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import IntegrityError, models, router, transaction
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django_countries import countries
from django_countries.fields import CountryField


class Category(models.Model):
    name = models.CharField("nome", max_length=120)
    slug = models.SlugField(unique=True)

    class Meta:
        ordering = ("name",)
        verbose_name = "categoria"
        verbose_name_plural = "categorie"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("shop:category", args=[self.slug])


class Product(models.Model):
    name = models.CharField("nome", max_length=180)
    slug = models.SlugField(unique=True, max_length=180)
    shop_position = models.PositiveIntegerField(
        "posizione nello shop", null=True, blank=True,
        help_text="I numeri più bassi vengono mostrati prima. I prodotti senza posizione vengono mostrati in fondo.",
    )
    categories = models.ManyToManyField(Category, verbose_name="categorie", related_name="products", blank=True)
    likes = models.PositiveIntegerField("mi piace", default=0, editable=False)
    shares = models.PositiveIntegerField("condivisioni", default=0, editable=False)
    product_type = models.CharField("tipologia", max_length=120, blank=True)
    description = models.TextField("descrizione", blank=True)
    seo_title = models.CharField(
        "titolo SEO", max_length=120, blank=True,
        help_text="Se vuoto, usa il titolo standard nella lingua della pagina.",
    )
    seo_description = models.CharField(
        "descrizione SEO", max_length=160, blank=True,
        help_text="Se vuota, ricava una breve descrizione dal contenuto della pagina.",
    )
    thumbnail = models.ImageField("miniatura", upload_to="products/thumbnails/", blank=True)
    related_products = models.ManyToManyField("self", verbose_name="prodotti correlati", blank=True)
    active = models.BooleanField("visibile", default=False)
    available = models.BooleanField("acquistabile", default=False)
    stock_quantity = models.PositiveIntegerField("quantità in magazzino", default=0)
    low_stock_threshold = models.PositiveIntegerField(
        "soglia scorte basse", default=0,
        help_text="Mostra «Quasi esaurito» sotto questa quantità. Usa 0 per disattivare l’avviso.",
    )
    shipping_weight_kg = models.DecimalField(
        "peso indicativo di spedizione in kg", max_digits=8, decimal_places=3,
        validators=[MinValueValidator(0)],
    )
    sku = models.CharField("SKU", max_length=64, unique=True, blank=True, null=True)
    vat_rate = models.DecimalField(
        "aliquota IVA (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Aliquota applicata al prezzo del prodotto, che si intende IVA inclusa.",
    )
    price = models.DecimalField("prezzo in EUR", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ("name",)
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=0), name="product_nonnegative_price"),
            models.CheckConstraint(condition=models.Q(vat_rate__range=(0, 100)), name="product_valid_vat_rate"),
        ]
        verbose_name = "prodotto"
        verbose_name_plural = "prodotti"

    def __str__(self):
        return self.name

    @property
    def purchasable_quantity(self):
        if not self.active or not self.available:
            return 0
        return min(self.stock_quantity, 999)

    @property
    def is_low_stock(self):
        return bool(self.purchasable_quantity and self.stock_quantity < self.low_stock_threshold)

    def get_absolute_url(self):
        return reverse("shop:product", args=[self.slug])


class ProductLike(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    visitor = models.UUIDField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("product", "user"), name="unique_shop_product_like"),
            models.UniqueConstraint(fields=("product", "visitor"), name="unique_shop_guest_like"),
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, visitor__isnull=True)
                    | models.Q(user__isnull=True, visitor__isnull=False)
                ),
                name="shop_like_has_one_identity",
            ),
        ]


class ProductShare(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    visitor = models.UUIDField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("product", "visitor"), name="unique_shop_product_share"),
        ]


class FasciaPrezzo(models.Model):
    nome = models.CharField(max_length=120, unique=True)
    predefinita = models.BooleanField(default=False)

    class Meta:
        ordering = ("nome",)
        verbose_name = "fascia di prezzo"
        verbose_name_plural = "fasce di prezzo"
        constraints = [
            models.UniqueConstraint(
                fields=("predefinita",),
                condition=models.Q(predefinita=True),
                name="unica_fascia_prezzo_predefinita",
            ),
        ]

    def __str__(self):
        return self.nome

    @classmethod
    def per_paese(cls, codice):
        codice = (codice or "").strip().upper()
        if codice not in countries:
            return None
        associazione = PaeseFasciaPrezzo.objects.select_related("fascia").filter(paese=codice).first()
        if associazione:
            return associazione.fascia
        return cls.objects.filter(predefinita=True).first()


class PaeseFasciaPrezzo(models.Model):
    paese = CountryField(unique=True)
    fascia = models.ForeignKey(FasciaPrezzo, on_delete=models.PROTECT, related_name="paesi")

    class Meta:
        verbose_name = "paese della fascia di prezzo"
        verbose_name_plural = "paesi delle fasce di prezzo"

    def __str__(self):
        return self.paese.name


class PrezzoProdotto(models.Model):
    prodotto = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prezzi_per_fascia")
    fascia = models.ForeignKey(FasciaPrezzo, on_delete=models.PROTECT, related_name="prezzi")
    importo = models.DecimalField(
        "prezzo in EUR", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)],
    )

    class Meta:
        verbose_name = "prezzo per fascia"
        verbose_name_plural = "prezzi per fascia"
        constraints = [
            models.UniqueConstraint(fields=("prodotto", "fascia"), name="prezzo_unico_per_prodotto_fascia"),
            models.CheckConstraint(condition=models.Q(importo__gte=0), name="prezzo_fascia_nonnegativo"),
        ]

    def __str__(self):
        return f"{self.prodotto} · {self.fascia}"

    @classmethod
    def per_paese(cls, prodotto, codice):
        fascia = FasciaPrezzo.per_paese(codice)
        if fascia is None:
            return None
        return cls.objects.filter(prodotto=prodotto, fascia=fascia).values_list("importo", flat=True).first()


class ImmagineProdotto(models.Model):
    prodotto = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="immagini")
    immagine = models.ImageField(upload_to="products/gallery/")
    testo_alternativo = models.CharField(max_length=180, blank=True)
    posizione = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("posizione", "pk")
        verbose_name = "immagine prodotto"
        verbose_name_plural = "immagini prodotto"


class CaratteristicaProdotto(models.Model):
    nome = models.CharField(max_length=120, unique=True)

    class Meta:
        ordering = ("nome",)
        verbose_name = "caratteristica prodotto"
        verbose_name_plural = "caratteristiche prodotto"

    def __str__(self):
        return self.nome


class ValoreCaratteristicaProdotto(models.Model):
    prodotto = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="caratteristiche")
    caratteristica = models.ForeignKey(CaratteristicaProdotto, on_delete=models.PROTECT)
    valore = models.TextField()

    class Meta:
        ordering = ("caratteristica__nome",)
        verbose_name = "valore della caratteristica"
        verbose_name_plural = "valori delle caratteristiche"
        constraints = [
            models.UniqueConstraint(fields=("prodotto", "caratteristica"), name="caratteristica_unica_per_prodotto"),
        ]


class Recensione(models.Model):
    prodotto = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="recensioni")
    data = models.DateTimeField(auto_now_add=True)
    descrizione = models.TextField(max_length=4000)
    rating = models.PositiveSmallIntegerField(
        "valutazione", choices=[(n, str(n)) for n in range(1, 6)],
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    foto = models.ImageField(upload_to="reviews/", blank=True)
    nome_utente = models.CharField(max_length=120)
    acquisto_verificato = models.BooleanField(default=False)
    email = models.EmailField()
    approvata = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ("-data", "-pk")
        verbose_name = "recensione"
        verbose_name_plural = "recensioni"
        constraints = [
            models.CheckConstraint(condition=models.Q(rating__range=(1, 5)), name="rating_recensione_da_uno_a_cinque"),
        ]

    def __str__(self):
        return f"{self.nome_utente} · {self.prodotto}"


def generate_order_code():
    """Genera un codice d’ordine di sei caratteri alfanumerici."""
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(6))


PAYMENT_LABELS = {
    "bank_transfer": _("Bonifico bancario"),
    "stripe": _("Paga con carta (via Stripe)"),
    "cash_on_delivery": _("Contrassegno in contanti"),
    "cash_on_delivery_card": _("Contrassegno con carta"),
    "cash_on_delivery_check": _("Contrassegno con assegno"),
}
CASH_ON_DELIVERY_METHODS = ("cash_on_delivery", "cash_on_delivery_card", "cash_on_delivery_check")


class Order(AddressDetails):
    class Status(models.TextChoices):
        RECEIVED = "received", _("In attesa di revisione")
        PROCESSING = "processing", _("In elaborazione")
        SHIPPED = "shipped", _("Spedito")
        CANCELLED = "cancelled", _("Annullato")
        DELETED = "deleted", _("Eliminato")

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField("riferimento ordine", max_length=6, unique=True, default=generate_order_code, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.RECEIVED)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders",
    )
    guest_claimable = models.BooleanField(default=False, editable=False)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    language = models.CharField(max_length=12, default="it")
    accepted_at = models.DateTimeField(null=True, blank=True)
    payment_confirmed_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    tracking_number = models.CharField(max_length=120, blank=True)
    cancellation_reason = models.TextField(max_length=2000, blank=True)

    shipping_method = models.CharField(max_length=500)
    shipping_notes = models.TextField(_("Note"), max_length=1000, blank=True)
    payment_method = models.CharField(max_length=40, blank=True)
    quoted_payment_method = models.CharField("metodo di pagamento scelto al checkout", max_length=40, blank=True)
    stock_reserved = models.BooleanField(default=False, editable=False)
    stripe_session_id = models.CharField(max_length=255, unique=True, null=True, blank=True, editable=False)
    stripe_payment_intent_id = models.CharField(max_length=255, unique=True, null=True, blank=True, editable=False)
    stripe_started_at = models.DateTimeField(null=True, blank=True, editable=False)
    shipping_cost = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0)])
    shipping_vat_breakdown = models.JSONField("dettaglio IVA corriere", default=list, blank=True)
    packing_cost = models.DecimalField("costo confezionamento", max_digits=14, decimal_places=2, null=True, blank=True)
    packing_vat_breakdown = models.JSONField("dettaglio IVA confezionamento", default=list, blank=True)
    promotion_name = models.CharField("promozione applicata", max_length=180, blank=True)
    promotion_breakdown = models.JSONField("dettaglio promozioni", default=list, blank=True)
    discount_amount = models.DecimalField("sconto promozione", max_digits=16, decimal_places=2, default=0)
    subtotal = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, default="EUR")

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "ordine"
        verbose_name_plural = "ordini"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            return super().save(*args, **kwargs)

        database = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        for _attempt in range(5):
            try:
                with transaction.atomic(using=database):
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not type(self).objects.using(database).filter(code=self.code).exists():
                    raise
                self.code = generate_order_code()
        raise IntegrityError("Impossibile assegnare un riferimento ordine univoco.")

    @property
    def is_cash_on_delivery(self):
        """Indica se il metodo registrato prevede il pagamento alla consegna."""
        return self.payment_method in CASH_ON_DELIVERY_METHODS

    @property
    def payment_label(self):
        """Restituisce il nome del metodo registrato o selezionato al checkout."""
        method = self.payment_method or self.quoted_payment_method
        return PAYMENT_LABELS.get(method, method)

    @property
    def promotion_discounts(self):
        """Restituisce gli sconti archiviati, inclusi quelli degli ordini precedenti."""
        if self.promotion_breakdown:
            return [(entry["name"], Decimal(entry["amount"])) for entry in self.promotion_breakdown]
        return [(self.promotion_name, self.discount_amount)] if self.discount_amount else []

    @property
    def total(self):
        return self.subtotal - self.discount_amount + self.shipping_cost

    def __str__(self):
        return self.code


class EcoparcelDraft(models.Model):
    checkout_reference = models.UUIDField()
    service = models.ForeignKey("packaging.ServizioSpedizione", on_delete=models.PROTECT)
    order = models.OneToOneField(Order, null=True, blank=True, on_delete=models.SET_NULL)
    retained = models.BooleanField(default=False)
    remote_id = models.CharField(max_length=12, blank=True)
    fingerprint = models.CharField(max_length=64, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    transportation_type = models.CharField(max_length=20, blank=True)
    delivery_point = models.JSONField(default=dict, blank=True)
    deposit_point = models.CharField(max_length=120, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("checkout_reference", "service", "transportation_type"), name="unique_checkout_ecoparcel_mode"),
        ]


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    product_name = models.CharField(max_length=180)
    product_sku = models.CharField(max_length=64, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    vat_rate = models.DecimalField("aliquota IVA (%)", max_digits=5, decimal_places=2, null=True, blank=True)
    discount_amount = models.DecimalField("sconto sulla riga", max_digits=16, decimal_places=2, default=0)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])

    @property
    def total(self):
        return self.quantity * self.unit_price


class OrderPackage(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="packages")
    package = models.ForeignKey("packaging.Confezione", on_delete=models.SET_NULL, null=True, blank=True)
    name = models.CharField(max_length=150)
    quantity = models.PositiveIntegerField()
    empty_slots = models.PositiveIntegerField()
    cost = models.DecimalField(max_digits=16, decimal_places=2)
    vat_rate = models.DecimalField("aliquota IVA (%)", max_digits=5, decimal_places=2, null=True, blank=True)
    contents = models.JSONField(default=list)

    class Meta:
        verbose_name = "confezione ordine"
        verbose_name_plural = "confezioni ordine"


class StripeCheckoutDraft(models.Model):
    reference = models.UUIDField(primary_key=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    order = models.OneToOneField(Order, on_delete=models.SET_NULL, null=True)
    coupon = models.ForeignKey("promotions.Coupon", on_delete=models.PROTECT, null=True)
    shipping_draft = models.OneToOneField(EcoparcelDraft, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True)
    stripe_session_id = models.CharField(max_length=255, unique=True, null=True)
    amount_cents = models.PositiveBigIntegerField()
    snapshot = models.JSONField(encoder=DjangoJSONEncoder, default=dict)
    cart_quantities = models.JSONField(default=dict)


class StripeRefund(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="stripe_refunds")
    stripe_id = models.CharField(max_length=255, unique=True)
    amount_cents = models.PositiveIntegerField()
    status = models.CharField(max_length=24)
    event_created = models.PositiveBigIntegerField()

    class Meta:
        verbose_name = "rimborso Stripe"
        verbose_name_plural = "rimborsi Stripe"

    @property
    def amount(self):
        return Decimal(self.amount_cents) / 100


class OrderSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    round_checkout_costs = models.BooleanField("Arrotondare costi di spedizione e confezionamento", default=False)
    bank_transfer_enabled = models.BooleanField("bonifico bancario attivo", default=False)
    stripe_enabled = models.BooleanField("Stripe Checkout attivo", default=False)
    bank_transfer_iban = models.CharField("IBAN", max_length=34, blank=True)
    bank_transfer_beneficiary = models.CharField("intestatario del conto", max_length=200, blank=True)
    auto_accept_orders = models.BooleanField("accetta gli ordini automaticamente", default=True)

    class Meta:
        verbose_name = "impostazioni ordini e pagamenti"
        verbose_name_plural = "impostazioni ordini e pagamenti"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="uniche_impostazioni_ordini")]

    def clean(self):
        super().clean()
        if self.bank_transfer_enabled and not (self.bank_transfer_iban and self.bank_transfer_beneficiary):
            raise ValidationError("Inserisci IBAN e intestatario per attivare il bonifico.")

    @classmethod
    def current(cls):
        return cls.objects.filter(pk=1).first() or cls()

    def __str__(self):
        return str(self._meta.verbose_name)
