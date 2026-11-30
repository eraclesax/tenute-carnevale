from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import path, reverse
from django.views.decorators.http import require_POST
from modeltranslation.admin import TranslationTabularInline

from config.translation_admin import LocalizedContentAdmin

from .models import (
    CaratteristicaProdotto, Category, FasciaPrezzo, ImmagineProdotto, PaeseFasciaPrezzo, Order, OrderLine, OrderSettings,
    PrezzoProdotto, Product, Recensione, ValoreCaratteristicaProdotto,
)
from .order_workflow import advance_order, next_step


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
    change_form_template = "admin/shop/order/change_form.html"
    list_display = ("reference", "created_at", "email", "customer_type", "status", "total")
    list_filter = ("status", "customer_type")
    search_fields = ("reference", "email", "shipping_last_name", "billing_company_name")
    inlines = (OrderLineInline,)
    readonly_fields = tuple(field.name for field in Order._meta.fields if not field.primary_key)

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        return [
            path(
                "<int:object_id>/avanza/",
                self.admin_site.admin_view(require_POST(self.advance)),
                name="shop_order_advance",
            ),
        ] + super().get_urls()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        order = self.get_object(request, object_id)
        step = next_step(order) if order and self.has_change_permission(request, order) else None
        return super().change_view(request, object_id, form_url, {**(extra_context or {}), "order_step": step})

    def advance(self, request, object_id):
        order = self.get_object(request, str(object_id))
        if order is None:
            raise Http404
        if not self.has_change_permission(request, order):
            raise PermissionDenied
        step = request.POST.get("step")
        delivery = request.POST.get("delivery")
        tracking_number = request.POST.get("tracking_number", "").strip()
        if delivery not in {"email", "silent"} or len(tracking_number) > 120:
            return HttpResponseBadRequest("Dati di avanzamento non validi.")
        if step == next_step(order) and advance_order(
            order, step, notify=delivery == "email", tracking_number=tracking_number,
        ):
            self.log_change(request, order, f"Avanzamento ordine: {step}")
            self.message_user(request, "Ordine aggiornato.", level=messages.SUCCESS)
        else:
            self.message_user(request, "L’ordine è già cambiato. Controlla lo stato attuale.", level=messages.WARNING)
        return redirect(reverse(f"{self.admin_site.name}:shop_order_change", args=[order.pk]))


@admin.register(OrderSettings)
class OrderSettingsAdmin(admin.ModelAdmin):
    fieldsets = (
        ("Metodi di pagamento", {"fields": (
            "bank_transfer_enabled", "bank_transfer_iban", "bank_transfer_beneficiary", "stripe_enabled",
        )}),
        ("Ordini e avvisi", {"fields": ("auto_accept_orders", "notification_email")}),
    )

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not OrderSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
