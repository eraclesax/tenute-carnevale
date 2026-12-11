from decimal import Decimal

import stripe

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
# from django.shortcuts import render
from django.urls import path, reverse
from django.utils.formats import number_format
from django.utils.html import format_html_join
from django.views.decorators.http import require_POST
# from django.views.decorators.http import require_http_methods
from modeltranslation.admin import TranslationTabularInline

from config.admin_copy import CopyObjectAdminMixin
from config.translation_admin import LocalizedContentAdmin
# from product_packaging.ecoparcel import EcoparcelError, deposit_points, save_draft

# from .ecoparcel_drafts import draft_amount
# from .models import EcoparcelDraft
from .models import (
    PAYMENT_LABELS, CaratteristicaProdotto, Category, FasciaPrezzo, ImmagineProdotto, PaeseFasciaPrezzo, Order, OrderLine, OrderPackage, OrderSettings,
    PrezzoProdotto, Product, Recensione, StripeRefund, ValoreCaratteristicaProdotto,
)
from .order_workflow import advance_order, cancel_order, next_step
from .stripe_checkout import expire_unpaid_checkout


@admin.register(Category)
class CategoryAdmin(CopyObjectAdminMixin, LocalizedContentAdmin):
    copy_name_field = "name"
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
class ProductAdmin(CopyObjectAdminMixin, LocalizedContentAdmin):
    copy_name_field = "name"
    copy_overrides = {"sku": None, "active": False, "available": False, "stock_quantity": 0, "likes": 0, "shares": 0}
    copy_children = ("immagini", "caratteristiche", "prezzi_per_fascia")
    list_display = ("name", "shop_position", "price", "active", "available")
    list_editable = ("shop_position",)
    list_filter = ("active", "available", "categories")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("categories", "related_products")
    inlines = (ImmagineProdottoInline, ValoreCaratteristicaProdottoInline, PrezzoProdottoInline)


class PaeseFasciaPrezzoInline(admin.TabularInline):
    model = PaeseFasciaPrezzo
    extra = 0


@admin.register(FasciaPrezzo)
class FasciaPrezzoAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "nome"
    copy_overrides = {"predefinita": False}
    copy_children = ("prezzi",)
    list_display = ("nome", "predefinita")
    inlines = (PaeseFasciaPrezzoInline,)


@admin.register(CaratteristicaProdotto)
class CaratteristicaProdottoAdmin(CopyObjectAdminMixin, LocalizedContentAdmin):
    copy_name_field = "nome"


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
    verbose_name = "prodotto ordinato"
    verbose_name_plural = "Prodotti ordinati"
    fields = ("product_name", "product_sku", "quantity", "unit_price", "discount_amount", "vat_rate")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        """Restituisce False per impedire l’aggiunta manuale del record dalla richiesta admin."""
        return False


class OrderPackageInline(admin.TabularInline):
    model = OrderPackage
    verbose_name = "confezione assegnata"
    verbose_name_plural = "Confezioni assegnate"
    fields = ("name", "quantity", "content_summary", "empty_slots", "cost", "vat_rate")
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
    verbose_name = "rimborso Stripe"
    verbose_name_plural = "Rimborsi Stripe"
    classes = ("collapse",)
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


# Scelta del deposito sospesa. I punti si gestiscono dal portale Ecoparcel.
# def deposit_point_label(point):
    # """Formatta le informazioni restituite da Ecoparcel per la tendina dei punti di deposito."""
    # parts = [str(point[key]) for key in ("name", "carrier", "address", "postcode", "city", "country", "point_type")
             # if point.get(key) and isinstance(point[key], (str, int, float))]
    # if point.get("distance_km") is not None:
        # parts.append(f"{point['distance_km']} km")
    # if point.get("latitude") and point.get("longitude"):
        # parts.append(f"{point['latitude']}, {point['longitude']}")
    # hours = point.get("opening_hours")
    # if isinstance(hours, dict):
        # parts.extend(f"{day} {hours[day]}" for day in hours)
    # elif isinstance(hours, str):
        # parts.append(hours)
    # parts.append(str(point["id"]))
    # return " · ".join(parts)


class OrderAdminForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ()
        labels = {
            "status": "Stato",
            "created_at": "Ricevuto il",
            "accepted_at": "Accettato il",
            "shipping_method": "Servizio di spedizione",
            "shipping_notes": "Note per la consegna",
            "tracking_number": "Numero di tracciamento",
            "shipped_at": "Spedito il",
            "phone": "Telefono",
            "user": "Account cliente",
            "payment_confirmed_at": "Pagamento confermato il",
            "subtotal": "Subtotale prodotti",
            "currency": "Valuta",
            "customer_type": "Tipo di cliente",
            "billing_tax_id": "Codice fiscale",
            "billing_company_name": "Denominazione",
            "billing_vat_number": "Partita IVA",
            "billing_recipient_code": "Codice destinatario",
            "cancellation_reason": "Motivo dell’annullamento",
            "reference": "Identificativo interno",
            "language": "Lingua dell’ordine",
            "stripe_session_id": "Sessione Stripe",
            "stripe_payment_intent_id": "Intento di pagamento Stripe",
            "stripe_started_at": "Pagamento Stripe avviato il",
        }
        help_texts = {
            "checkout_payment_method": "È la scelta del cliente al checkout. Può comparire prima che il metodo venga registrato per l’ordine.",
            "registered_payment_method": "È il metodo associato all’ordine. La data di conferma indica quando è stato registrato l’incasso.",
            "stock_reservation": "Se attiva, la riserva indica che le quantità sono già state scalate mentre l’ordine attende l’incasso.",
        }


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    form = OrderAdminForm
    change_form_template = "admin/shop/order/change_form.html"
    list_display = ("code", "created_at", "email", "customer_type", "status", "total")
    list_filter = ("status", "customer_type")
    search_fields = ("code", "reference", "email", "shipping_last_name", "billing_company_name")
    inlines = (OrderLineInline, OrderPackageInline, StripeRefundInline)

    fieldsets = (
        ("Riepilogo ordine", {"fields": (("code", "status", "order_total"), ("created_at", "accepted_at"))}),
        ("Spedizione", {"fields": (
            "shipping_address", "shipping_method", "shipping_notes", ("tracking_number", "shipped_at"),
        )}),
        ("Contatti", {"fields": (("email", "phone"), "user")}),
        ("Pagamento e importi", {"fields": (
            "checkout_payment_method", "registered_payment_method", "payment_confirmed_at",
            ("subtotal", "carrier_cost", "packing_cost"), ("promotion_summary", "discount_amount"), "currency", "shipping_vat_summary", "packing_vat_summary", "stripe_refunded_total",
        )}),
        ("Fatturazione", {"fields": (
            "customer_type", "billing_address", "billing_tax_id",
            ("billing_company_name", "billing_vat_number", "billing_recipient_code"),
        )}),
        ("Magazzino e annullamento", {"fields": ("stock_reservation", "cancellation_reason")}),
        ("Dati tecnici", {"classes": ("collapse",), "fields": (
            "reference", "language", "stripe_session_id", "stripe_payment_intent_id", "stripe_started_at",
        )}),
    )
    readonly_fields = (
        "code", "status", "order_total", "created_at", "accepted_at", "shipping_address", "shipping_method",
        "shipping_notes", "tracking_number", "shipped_at", "email", "phone", "user", "checkout_payment_method",
        "registered_payment_method", "payment_confirmed_at", "subtotal", "carrier_cost", "packing_cost", "promotion_summary", "discount_amount",
        "currency", "shipping_vat_summary", "packing_vat_summary", "stripe_refunded_total", "customer_type", "billing_address", "billing_tax_id",
        "billing_company_name", "billing_vat_number", "billing_recipient_code", "stock_reservation",
        "cancellation_reason", "reference", "language", "stripe_session_id", "stripe_payment_intent_id", "stripe_started_at",
    )

    @admin.display(description="Totale ordine")
    def order_total(self, order):
        """Formatta il totale nella valuta dell’ordine."""
        return f"{number_format(order.total, decimal_pos=2)} {order.currency}"

    @admin.display(description="Promozioni applicate")
    def promotion_summary(self, order):
        """Mostra gli sconti archiviati come voci separate."""
        return format_html_join(
            ", ", "{} · −{} {}",
            ((name, number_format(amount, decimal_pos=2), order.currency) for name, amount in order.promotion_discounts),
        ) or "—"

    @admin.display(description="Costo del corriere")
    def carrier_cost(self, order):
        """Mostra la quota del corriere al netto del confezionamento."""
        amount = order.shipping_cost - (order.packing_cost or 0)
        return f"{number_format(amount, decimal_pos=2)} {order.currency}"

    @admin.display(description="Dettaglio IVA del corriere")
    def shipping_vat_summary(self, order):
        """Mostra l’imponibile e l’IVA del corriere per ogni aliquota registrata."""
        return self.vat_summary(order.shipping_vat_breakdown, order.currency)

    @admin.display(description="Dettaglio IVA del confezionamento")
    def packing_vat_summary(self, order):
        """Mostra l’imponibile e l’IVA del confezionamento per aliquota."""
        return self.vat_summary(order.packing_vat_breakdown, order.currency)

    @staticmethod
    def vat_summary(breakdown, currency):
        """Formatta le quote IVA registrate nella valuta dell’ordine."""
        return format_html_join(
            "", "<div>{} {} netto + {} {} IVA ({}%)</div>",
            (
                (number_format(Decimal(row["net"]), decimal_pos=2), currency,
                 number_format(Decimal(row["vat"]), decimal_pos=2), currency,
                 number_format(Decimal(row["rate"]), decimal_pos=2))
                for row in breakdown
            ),
        ) or "—"

    @admin.display(description="Metodo scelto al checkout")
    def checkout_payment_method(self, order):
        """Mostra la scelta iniziale del cliente con la relativa spiegazione."""
        method = order.quoted_payment_method
        return PAYMENT_LABELS.get(method, method) if method else "Nessuna scelta registrata"

    @admin.display(description="Metodo di pagamento registrato")
    def registered_payment_method(self, order):
        """Mostra il metodo registrato per l’ordine, indipendentemente dallo stato dell’incasso."""
        method = order.payment_method
        return PAYMENT_LABELS.get(method, method) if method else "In attesa di registrazione"

    @admin.display(description="Scorte riservate")
    def stock_reservation(self, order):
        """Mostra se il magazzino mantiene una riserva in attesa dell’incasso."""
        return "Sì" if order.stock_reserved else "No"

    @admin.display(description="Destinatario e indirizzo di consegna")
    def shipping_address(self, order):
        """Mostra i dati di consegna nell’ordine in cui si leggono su un’etichetta."""
        return self.address_summary(order, "shipping")

    @admin.display(description="Intestatario e indirizzo di fatturazione")
    def billing_address(self, order):
        """Mostra i dati di fatturazione registrati nell’ordine."""
        return self.address_summary(order, "billing")

    def address_summary(self, order, prefix):
        """Formatta le righe dell’indirizzo salvato per spedizione o fatturazione."""
        first, last, street, extra, postcode, city, region, country = (
            getattr(order, f"{prefix}_{name}")
            for name in ("first_name", "last_name", "address_line_1", "address_line_2",
                         "postal_code", "city", "region", "country")
        )
        name = " ".join(filter(None, (first, last)))
        if prefix == "billing" and order.billing_company_name:
            name = order.billing_company_name
        locality = " ".join(filter(None, (postcode, city)))
        if region:
            locality = " · ".join(filter(None, (locality, region)))
        return format_html_join(
            "", "<div>{}</div>", ((line,) for line in (name, street, extra, locality, country.name) if line),
        ) or "—"

    @admin.display(description="Totale rimborsato (Stripe)")
    def stripe_refunded_total(self, order):
        """Restituisce il totale formattato dei rimborsi riusciti per l’ordine, con la relativa etichetta."""
        refunded = order.stripe_refunds.filter(status="succeeded").aggregate(total=Sum("amount_cents", default=0))
        amount = Decimal(refunded["total"]) / 100
        label = "Totale" if amount and amount >= order.total else "Parziale" if amount else ""
        return f"{amount:.2f} {order.currency}" + (f" · {label}" if label else "")

    def has_add_permission(self, request):
        """Restituisce False per impedire l’aggiunta manuale del record dalla richiesta admin."""
        return False

    def get_urls(self):
        """Restituisce le rotte admin per avanzare o annullare un ordine, insieme alle rotte standard."""
        return [
            # path(
                # "<int:object_id>/ecoparcel/",
                # self.admin_site.admin_view(require_http_methods(["GET", "POST"])(self.ecoparcel_deposit)),
                # name="shop_order_ecoparcel_deposit",
            # ),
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
            "order_step": next_step(order) if editable else None,
            "ecoparcel_draft": getattr(order, "ecoparceldraft", None),
            # "can_select_deposit": editable and order.status != Order.Status.DELETED,
            "can_cancel_order": editable and order.status != Order.Status.DELETED,
        }
        return super().change_view(request, object_id, form_url, context)

    # def ecoparcel_deposit(self, request, object_id):
        # order = self.get_object(request, str(object_id))
        # if order is None or order.status == Order.Status.DELETED:
            # raise Http404
        # if not self.has_change_permission(request, order):
            # raise PermissionDenied
        # draft = EcoparcelDraft.objects.filter(order=order, transportation_type="locker_to_door").first()
        # if draft is None or not draft.remote_id:
            # raise Http404

        # choices = []
        # error = ""
        # try:
            # choices = [(str(point["id"]), deposit_point_label(point)) for point in deposit_points(draft.remote_id)]
        # except EcoparcelError:
            # error = "Impossibile caricare i punti di deposito da Ecoparcel. Riprova tra poco."
        # form = forms.Form(request.POST if request.method == "POST" else None)
        # form.fields["point"] = forms.ChoiceField(
            # label="Punto di deposito", choices=[("", "Seleziona un punto"), *choices], initial=draft.deposit_point,
        # )
        # change_url = reverse(f"{self.admin_site.name}:shop_order_change", args=[order.pk])
        # if choices and request.method == "POST" and form.is_valid():
            # point_id = form.cleaned_data["point"]
            # try:
                # result = save_draft({"shipper_details": {"pudo_point": point_id}}, draft.remote_id)
            # except EcoparcelError:
                # form.add_error("point", "Ecoparcel non ha confermato il punto di deposito. Riprova o verifica la bozza.")
            # else:
                # draft.deposit_point = point_id
                # draft.save(update_fields=["deposit_point", "updated_at"])
                # self.log_change(request, order, "Punto di deposito Ecoparcel aggiornato")
                # self.message_user(request, "Punto di deposito salvato nella bozza Ecoparcel.")
                # amount = draft_amount(result)
                # if amount is None:
                    # self.message_user(
                        # request, "Verifica la disponibilità e gli avvisi della bozza sul portale.", level=messages.WARNING,
                    # )
                # elif amount != draft.amount:
                    # self.message_user(
                        # request, f"Ecoparcel ha ricalcolato il costo della bozza a {amount:.2f} €.",
                        # level=messages.WARNING,
                    # )
                # return redirect(change_url)

        # return render(request, "admin/shop/order/ecoparcel_deposit.html", {
            # **self.admin_site.each_context(request), "title": f"Punto di deposito Ecoparcel · {order.code}",
            # "draft": draft, "form": form, "error": error, "has_points": bool(choices), "change_url": change_url,
        # })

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
        was_pending_stripe = (
            order.status == Order.Status.RECEIVED and order.payment_method == "stripe"
            and not order.payment_confirmed_at
        )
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
        ("Ordini", {"fields": ("auto_accept_orders",)}),
    )

    def has_add_permission(self, request):
        """Indica se l’utente può creare la configurazione quando ancora assente."""
        return super().has_add_permission(request) and not OrderSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Restituisce False per impedire l’eliminazione manuale del record dalla richiesta admin."""
        return False
