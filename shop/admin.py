from django.contrib import admin

from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "active", "available")
    list_filter = ("active", "available", "category")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
