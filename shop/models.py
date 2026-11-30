from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse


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

    class Meta:
        ordering = ("name",)
        verbose_name = "prodotto"
        verbose_name_plural = "prodotti"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("shop:product", args=[self.slug])


class Variant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    name = models.CharField("formato", max_length=120)
    sku = models.CharField("SKU", max_length=64, unique=True)
    price = models.DecimalField("prezzo in EUR", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    active = models.BooleanField("selezionabile", default=True)

    class Meta:
        ordering = ("price", "pk")
        verbose_name = "variante"
        verbose_name_plural = "varianti"
        constraints = [models.CheckConstraint(condition=models.Q(price__gte=0), name="variant_nonnegative_price")]

    def __str__(self):
        return f"{self.product} – {self.name}"
