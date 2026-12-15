import uuid

from django.conf import settings
from django.db import models
from django_countries.fields import CountryField

from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    verified_email = models.EmailField(null=True, unique=True, editable=False)
    email_verification_key = models.UUIDField(default=uuid.uuid4, editable=False)

    @property
    def has_verified_email(self):
        """Indica se l’indirizzo corrente coincide con quello verificato."""
        return bool(self.verified_email and self.verified_email == self.email.strip().lower())

    def invalidate_email_verification(self):
        """Revoca la verifica e i link di conferma già inviati."""
        self.verified_email = None
        self.email_verification_key = uuid.uuid4()


class AddressDetails(models.Model):
    class CustomerType(models.TextChoices):
        PRIVATE = "private", "Privato"
        BUSINESS = "business", "Azienda"

    customer_type = models.CharField(max_length=10, choices=CustomerType.choices)
    shipping_first_name = models.CharField(max_length=100)
    shipping_last_name = models.CharField(max_length=100)
    shipping_address_line_1 = models.CharField(max_length=200)
    shipping_address_line_2 = models.CharField(max_length=200, blank=True)
    shipping_city = models.CharField(max_length=100)
    shipping_postal_code = models.CharField(max_length=20, blank=True)
    shipping_region = models.CharField(max_length=100, blank=True)
    shipping_country = CountryField()

    billing_first_name = models.CharField(max_length=100, blank=True)
    billing_last_name = models.CharField(max_length=100, blank=True)
    billing_tax_id = models.CharField(max_length=50, blank=True)
    billing_address_line_1 = models.CharField(max_length=200)
    billing_address_line_2 = models.CharField(max_length=200, blank=True)
    billing_city = models.CharField(max_length=100)
    billing_postal_code = models.CharField(max_length=20, blank=True)
    billing_region = models.CharField(max_length=100, blank=True)
    billing_country = CountryField()
    billing_company_name = models.CharField(max_length=200, blank=True)
    billing_vat_number = models.CharField(max_length=50, blank=True)
    billing_recipient_code = models.CharField(max_length=30, blank=True)

    class Meta:
        abstract = True


class SavedAddress(AddressDetails):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_addresses")
    label = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ("-is_default", "pk")
        verbose_name = "indirizzo salvato"
        verbose_name_plural = "indirizzi salvati"
        constraints = [
            models.UniqueConstraint(fields=("user",), condition=models.Q(is_default=True), name="one_default_address_per_user"),
        ]

    def __str__(self):
        return self.label


class ItalianLocality(models.Model):
    postal_code = models.CharField(max_length=5)
    city = models.CharField(max_length=100)
    province = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("postal_code", "city", "province"), name="unique_italian_locality"),
        ]
