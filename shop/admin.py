from django.contrib import admin
from modeltranslation.admin import TranslationTabularInline

from config.translation_admin import LocalizedContentAdmin

from .models import (
    CaratteristicaProdotto, Category, FasciaPrezzo, ImmagineProdotto, PaeseFasciaPrezzo, Order, OrderLine,
    PrezzoProdotto, Product, Recensione, ValoreCaratteristicaProdotto,
)


@admin.register(Category)
class CategoryAdmin(LocalizedContentAdmin):
    prepopulated_fields = {"slug": ("name",)}


class PrezzoProdottoInline(admin.TabularInline):
    model = PrezzoProdotto
    extra = 0


class ImmagineProdottoInline(TranslationTabularInline):
    model = ImmagineProdotto
    extra = 0


class ValoreCaratteristicaProdottoInline(TranslationTabularInline):
    model = ValoreCaratteristicaProdotto
    extra = 0


@admin.register(Product)
class ProductAdmin(LocalizedContentAdmin):
    list_display = ("name", "price", "active", "available")
    list_filter = ("active", "available", "categories")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("categories", "related_products")
    inlines = (ImmagineProdottoInline, ValoreCaratteristicaProdottoInline, PrezzoProdottoInline)


class PaeseFasciaPrezzoInline(admin.TabularInline):
    model = PaeseFasciaPrezzo
    extra = 0


@admin.register(FasciaPrezzo)
class FasciaPrezzoAdmin(admin.ModelAdmin):
    list_display = ("nome", "predefinita")
    inlines = (PaeseFasciaPrezzoInline,)


admin.site.register(CaratteristicaProdotto, LocalizedContentAdmin)


@admin.register(Recensione)
class RecensioneAdmin(admin.ModelAdmin):
    list_display = ("nome_utente", "prodotto", "rating", "approvata", "acquisto_verificato", "data")
    list_filter = ("approvata", "acquisto_verificato", "rating")
    list_editable = ("approvata", "acquisto_verificato")
    list_select_related = ("prodotto",)
    search_fields = ("nome_utente", "email", "prodotto__name")
    autocomplete_fields = ("prodotto",)


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    fields = ("product_name", "product_sku", "quantity", "unit_price")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("reference", "created_at", "email", "customer_type", "status", "total")
    list_filter = ("status", "customer_type")
    search_fields = ("reference", "email", "shipping_last_name", "billing_company_name")
    inlines = (OrderLineInline,)
    readonly_fields = tuple(field.name for field in Order._meta.fields if not field.primary_key)

    def has_add_permission(self, request):
        return False
