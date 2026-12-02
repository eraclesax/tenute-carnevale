from decimal import Decimal

import stripe

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import path, reverse
from django.views.decorators.http import require_POST
from modeltranslation.admin import TranslationTabularInline

from config.translation_admin import LocalizedContentAdmin

from .models import (
    CaratteristicaProdotto, Category, FasciaPrezzo, ImmagineProdotto, PaeseFasciaPrezzo, Order, OrderLine, OrderPackage, OrderShipment, OrderSettings,
    PrezzoProdotto, Product, Recensione, StripeRefund, ValoreCaratteristicaProdotto,
)
from .order_workflow import advance_order, cancel_order, next_step
from .stripe_checkout import expire_unpaid_checkout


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
        """Restituisce False per impedire l’aggiunta manuale del record dalla richiesta admin."""
        return False


class OrderShipmentInline(admin.TabularInline):
    model = OrderShipment
    fields = ("method", "cost", "tracking_number")
    readonly_fields = ("method", "cost")
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        """Mantiene la creazione delle spedizioni nel checkout."""
        return False


class OrderPackageInline(admin.TabularInline):
    model = OrderPackage
    fields = ("shipment", "name", "quantity", "content_summary", "empty_slots", "cost")
    readonly_fields = fields
    extra = 0
    can_delete = False

    @admin.display(description="Prodotti assegnati")
    def content_summary(self, group):
        """Restituisce un riepilogo testuale dei prodotti contenuti nel gruppo di confezioni."""
        return ", ".join(f"{line['quantity']} × {line['product']}" for line in group.contents)

    def has_add_permission(self, request, obj=None):
        """Restituisce False per impedire l’aggiunta manuale del record dalla richiesta admin."""
        return False

    def has_view_permission(self, request, obj=None):
        """Indica se l’utente della richiesta può vedere i dettagli associati all’ordine."""
        return request.user.has_perm("shop.view_order") or request.user.has_perm("shop.change_order")


class StripeRefundInline(admin.TabularInline):
    model = StripeRefund
    fields = ("stripe_id", "amount", "status")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        """Restituisce False per impedire l’aggiunta manuale del record dalla richiesta admin."""
        return False

    def has_view_permission(self, request, obj=None):
        """Indica se l’utente della richiesta può vedere i dettagli associati all’ordine."""
        return request.user.has_perm("shop.view_order") or request.user.has_perm("shop.change_order")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    change_form_template = "admin/shop/order/change_form.html"
    list_display = ("code", "created_at", "email", "customer_type", "status", "total")
    list_filter = ("status", "customer_type")
    search_fields = ("code", "reference", "email", "shipping_last_name", "billing_company_name")
    inlines = (OrderLineInline, OrderShipmentInline, OrderPackageInline, StripeRefundInline)

    @admin.display(description="Totale rimborsato (Stripe)")
    def stripe_refunded_total(self, order):
        """Restituisce il totale formattato dei rimborsi riusciti per l’ordine, con la relativa etichetta."""
        refunded = order.stripe_refunds.filter(status="succeeded").aggregate(total=Sum("amount_cents", default=0))
        amount = Decimal(refunded["total"]) / 100
        label = "Totale" if amount and amount >= order.total else "Parziale" if amount else ""
        return f"{amount:.2f} {order.currency}" + (f" · {label}" if label else "")
    readonly_fields = tuple(field.name for field in Order._meta.fields if not field.primary_key) + ("stripe_refunded_total",)

    def has_add_permission(self, request):
        """Restituisce False per impedire l’aggiunta manuale del record dalla richiesta admin."""
        return False

    def get_urls(self):
        """Restituisce le rotte admin per avanzare o annullare un ordine, insieme alle rotte standard."""
        return [
            path(
                "<int:object_id>/avanza/",
                self.admin_site.admin_view(require_POST(self.advance)),
                name="shop_order_advance",
            ),
            path(
                "<int:object_id>/annulla/",
                self.admin_site.admin_view(require_POST(self.cancel)),
                name="shop_order_cancel",
            ),
        ] + super().get_urls()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        order = self.get_object(request, object_id)
        editable = order is not None and self.has_change_permission(request, order)
        context = {
            **(extra_context or {}),
            "has_split_shipping": order is not None and order.shipments.count() > 1,
            "order_step": next_step(order) if editable else None,
            "can_cancel_order": editable and order.status != Order.Status.DELETED,
        }
        return super().change_view(request, object_id, form_url, context)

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


    def cancel(self, request, object_id):
        order = self.get_object(request, str(object_id))
        if order is None:
            raise Http404
        if not self.has_change_permission(request, order):
            raise PermissionDenied
        delivery = request.POST.get("delivery")
        reason = request.POST.get("reason", "").strip()
        if delivery not in {"email", "silent"} or len(reason) > 2000:
            return HttpResponseBadRequest("Dati di annullamento non validi.")

        change_url = reverse(f"{self.admin_site.name}:shop_order_change", args=[order.pk])
        was_pending_stripe = order.status == Order.Status.RECEIVED and order.payment_method == "stripe"
        if was_pending_stripe:
            try:
                expired = expire_unpaid_checkout(order)
            except stripe.StripeError:
                expired = False
            if not expired:
                self.message_user(
                    request, "Stripe non ha confermato la chiusura della sessione. Verifica il pagamento e riprova.",
                    level=messages.WARNING,
                )
                return redirect(change_url)
            # The expiration webhook may have already restored the stock.
            order.refresh_from_db()

        if cancel_order(order, reason=reason, notify=delivery == "email"):
            self.log_change(request, order, "Annullamento ordine")
            self.message_user(request, "Ordine annullato.", level=messages.SUCCESS)
        else:
            self.message_user(request, "L’ordine è già cambiato. Controlla lo stato attuale.", level=messages.WARNING)
        return redirect(change_url)


@admin.register(OrderSettings)
class OrderSettingsAdmin(admin.ModelAdmin):
    fieldsets = (
        ("Metodi di pagamento", {"fields": (
            "bank_transfer_enabled", "bank_transfer_iban", "bank_transfer_beneficiary", "stripe_enabled",
        )}),
        ("Costi", {"fields": ("round_checkout_costs",)}),
        ("Ordini e avvisi", {"fields": ("auto_accept_orders", "notification_email")}),
    )

    def has_add_permission(self, request):
        """Indica se l’utente può creare la configurazione quando ancora assente."""
        return super().has_add_permission(request) and not OrderSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Restituisce False per impedire l’eliminazione manuale del record dalla richiesta admin."""
        return False
