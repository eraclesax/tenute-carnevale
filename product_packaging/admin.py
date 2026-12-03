from django.contrib import admin

from .models import Confezione, PaeseZonaSpedizione, ServizioSpedizione, TariffaSpedizione, ZonaSpedizione


@admin.register(Confezione)
class ConfezioneAdmin(admin.ModelAdmin):
    list_display = ("nome", "capacita", "stock_quantity", "disponibile", "costo", "costo_riempitivo")
    list_filter = ("disponibile",)
    search_fields = ("nome", "prodotti__name")
    autocomplete_fields = ("prodotti",)


class PaeseZonaSpedizioneInline(admin.TabularInline):
    model = PaeseZonaSpedizione
    extra = 0


@admin.register(ZonaSpedizione)
class ZonaSpedizioneAdmin(admin.ModelAdmin):
    inlines = (PaeseZonaSpedizioneInline,)


class TariffaSpedizioneInline(admin.TabularInline):
    model = TariffaSpedizione
    extra = 0


@admin.register(ServizioSpedizione)
class ServizioSpedizioneAdmin(admin.ModelAdmin):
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
