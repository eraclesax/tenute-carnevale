from django.contrib import admin

from .models import Certificate, RobotsSettings


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("title", "uploaded_at", "active")
    list_filter = ("active",)
    search_fields = ("title", "description")
    readonly_fields = ("uploaded_at",)


@admin.register(RobotsSettings)
class RobotsSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        """Consente di ripristinare la configurazione se manca."""
        return super().has_add_permission(request) and not RobotsSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Mantiene il record anche quando vengono rimossi tutti i blocchi."""
        return False
