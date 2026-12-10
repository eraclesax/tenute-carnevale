from django import forms
from django.contrib import admin

from config.admin_copy import CopyObjectAdminMixin

from .models import Confezione, PaeseZonaSpedizione, ServizioSpedizione, TariffaSpedizione, ZonaSpedizione


@admin.register(Confezione)
class ConfezioneAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "nome"
    copy_overrides = {"disponibile": False, "stock_quantity": 0}
    list_display = ("nome", "capacita", "stock_quantity", "disponibile", "costo", "costo_riempitivo")
    list_filter = ("disponibile",)
    search_fields = ("nome", "prodotti__name")
    autocomplete_fields = ("prodotti",)


class PaeseZonaSpedizioneInline(admin.TabularInline):
    model = PaeseZonaSpedizione
    extra = 0


class ZonaSpedizioneForm(forms.ModelForm):
    cap_inclusi_file = forms.FileField(label="File di testo per i CAP inclusi", required=False)
    cap_esclusi_file = forms.FileField(label="File di testo per i CAP esclusi", required=False)

    class Meta:
        model = ZonaSpedizione
        fields = ("nome", "cap_inclusi", "cap_inclusi_file", "cap_esclusi", "cap_esclusi_file")

    def clean(self):
        cleaned = super().clean()
        for field in ("cap_inclusi", "cap_esclusi"):
            upload = cleaned.get(f"{field}_file")
            if upload:
                try:
                    codes = upload.read().decode("utf-8-sig")
                except UnicodeDecodeError:
                    self.add_error(f"{field}_file", "Carica un file di testo con codifica UTF-8.")
                    continue
                cleaned[field] = "\n".join(filter(None, (cleaned.get(field), codes)))
        return cleaned


@admin.register(ZonaSpedizione)
class ZonaSpedizioneAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "nome"
    copy_children = ("paesi",)
    form = ZonaSpedizioneForm
    inlines = (PaeseZonaSpedizioneInline,)


class TariffaSpedizioneInline(admin.TabularInline):
    model = TariffaSpedizione
    extra = 0


@admin.register(ServizioSpedizione)
class ServizioSpedizioneAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "nome"
    copy_unique_name = True
    copy_overrides = {"attivo": False}
    copy_children = ("tariffe",)
    fieldsets = (
        (None, {"fields": (
            "corriere", "nome", "attivo", "prodotti_ammessi",
            "permette_contrassegno", "contrassegno_carta", "contrassegno_assegno",
            "coefficiente_pesovolumetrico", "fuel_surcharge",
        )}),
        ("API Ecoparcel", {"fields": (
            "ecoparcel_live_rates", "ecoparcel_transportation_type", "ecoparcel_package_type",
            "ecoparcel_additional_protection", "ecoparcel_flexible_cancellation", "ecoparcel_supplier_vat_rate",
        )}),
    )
    autocomplete_fields = ("prodotti_ammessi",)
    list_display = ("corriere", "nome", "attivo", "permette_contrassegno", "contrassegno_carta", "contrassegno_assegno")
    list_filter = ("attivo", "permette_contrassegno", "contrassegno_carta", "contrassegno_assegno")
    inlines = (TariffaSpedizioneInline,)
