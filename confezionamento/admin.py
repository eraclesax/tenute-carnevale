from django.contrib import admin

from .models import Confezione, PaeseZonaSpedizione, ServizioSpedizione, TariffaSpedizione, ZonaSpedizione


@admin.register(Confezione)
class ConfezioneAdmin(admin.ModelAdmin):
    list_display = ("nome", "prodotto", "disponibile", "costo")
    list_filter = ("disponibile",)
    list_select_related = ("prodotto",)
    search_fields = ("nome", "prodotto__name")
    autocomplete_fields = ("prodotto",)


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
    list_display = ("corriere", "nome", "attivo")
    list_filter = ("attivo",)
    inlines = (TariffaSpedizioneInline,)
