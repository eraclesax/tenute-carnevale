from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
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
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    description = models.TextField("descrizione", blank=True)
    image = models.ImageField("immagine", upload_to="products/", blank=True)
    active = models.BooleanField("visibile", default=False)
    available = models.BooleanField("acquistabile", default=False)
    sku = models.CharField("SKU", max_length=64, unique=True, blank=True, null=True)
    price = models.DecimalField("prezzo in EUR", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ("name",)
        constraints = [models.CheckConstraint(condition=models.Q(price__gte=0), name="product_nonnegative_price")]
        verbose_name = "prodotto"
        verbose_name_plural = "prodotti"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("shop:product", args=[self.slug])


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
