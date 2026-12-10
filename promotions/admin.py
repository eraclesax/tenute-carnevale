from uuid import uuid4

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils.html import format_html

from config.admin_copy import CopyObjectAdminMixin

from .models import Coupon, CouponUse, Promotion, ReferralCustomer


class GenerateCouponsForm(forms.Form):
    quantity = forms.IntegerField(label="Numero di coupon", min_value=1, max_value=500, initial=1)
    owner = forms.ModelChoiceField(label="Cliente del passaparola", queryset=ReferralCustomer.objects.all(), required=False)
    max_uses = forms.IntegerField(label="Utilizzi massimi per coupon", min_value=1, required=False)


@admin.register(ReferralCustomer)
class ReferralCustomerAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "name"
    copy_overrides = {"account_id": None}
    list_display = ("name", "phone", "account")
    search_fields = ("name", "phone", "account__email")
    autocomplete_fields = ("account",)


class CouponUseInline(admin.TabularInline):
    model = CouponUse
    fields = ("order_link", "created_at")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Ordine")
    def order_link(self, use):
        """Collega al dettaglio dell’ordine che ha usato il coupon."""
        return format_html('<a href="{}">{}</a>', reverse("admin:shop_order_change", args=[use.order_id]), use.order.code)


@admin.register(Coupon)
class CouponAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    def copied_values(self, source):
        """Assegna un codice nuovo alla copia del coupon."""
        return {**super().copied_values(source), "code": uuid4().hex[:16].upper()}

    list_display = ("code", "promotion", "owner", "max_uses")
    list_filter = ("promotion",)
    search_fields = ("code", "owner__name", "owner__phone")
    autocomplete_fields = ("owner",)
    inlines = (CouponUseInline,)


@admin.register(Promotion)
class PromotionAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "name"
    copy_overrides = {"active": False}
    list_display = ("name", "kind", "theme", "active", "starts_at", "ends_at")
    list_filter = ("kind", "theme", "active")
    autocomplete_fields = ("products",)
    readonly_fields = ("generate_link",)

    @admin.display(description="Generazione coupon")
    def generate_link(self, promotion):
        """Mostra il collegamento per generare coupon nella promozione salvata."""
        if promotion and promotion.pk and promotion.kind == Promotion.Kind.COUPON:
            return format_html('<a href="{}">Genera coupon</a>', reverse("admin:promotions_generate", args=[promotion.pk]))
        return "Disponibile dopo il salvataggio per le promozioni con coupon."

    def get_urls(self):
        return [
            path("<int:pk>/genera-coupon/", self.admin_site.admin_view(self.generate), name="promotions_generate"),
        ] + super().get_urls()

    def generate(self, request, pk):
        promotion = get_object_or_404(Promotion, pk=pk, kind=Promotion.Kind.COUPON)
        if not self.has_change_permission(request, promotion) or not request.user.has_perm("promotions.add_coupon"):
            raise PermissionDenied
        form = GenerateCouponsForm(request.POST if request.method == "POST" else None)
        if form.is_valid():
            data = form.cleaned_data
            coupons = Coupon.objects.bulk_create([
                Coupon(promotion=promotion, code=uuid4().hex[:6].upper(), owner=data["owner"], max_uses=data["max_uses"])
                for _ in range(data["quantity"])
            ])
            self.message_user(request, f"Creati {len(coupons)} coupon.", messages.SUCCESS)
            return redirect(reverse("admin:promotions_coupon_changelist") + f"?promotion__id__exact={promotion.pk}")
        return render(request, "admin/promotions/promotion/generate.html", {
            **self.admin_site.each_context(request), "title": f"Genera coupon · {promotion}", "form": form,
            "opts": self.model._meta,
        })
