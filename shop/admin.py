from django.contrib import admin

from .models import Category, FasciaPrezzo, PaeseFasciaPrezzo, PrezzoProdotto, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}


class PrezzoProdottoInline(admin.TabularInline):
    model = PrezzoProdotto
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "active", "available")
    list_filter = ("active", "available", "category")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
    inlines = (PrezzoProdottoInline,)


class PaeseFasciaPrezzoInline(admin.TabularInline):
    model = PaeseFasciaPrezzo
    extra = 0


@admin.register(FasciaPrezzo)
class FasciaPrezzoAdmin(admin.ModelAdmin):
    list_display = ("nome", "predefinita")
    inlines = (PaeseFasciaPrezzoInline,)
