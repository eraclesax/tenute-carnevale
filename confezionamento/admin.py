from django.contrib import admin

from .models import Confezione


@admin.register(Confezione)
class ConfezioneAdmin(admin.ModelAdmin):
    list_display = ("nome", "prodotto", "disponibile", "costo")
    list_filter = ("disponibile",)
    list_select_related = ("prodotto",)
    search_fields = ("nome", "prodotto__name")
    autocomplete_fields = ("prodotto",)
