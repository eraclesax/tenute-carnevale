from django.contrib import admin
from django.utils.html import format_html

from config.admin_copy import CopyObjectAdminMixin

from .models import Certificate, RobotsSettings


@admin.register(Certificate)
class CertificateAdmin(CopyObjectAdminMixin, admin.ModelAdmin):
    copy_name_field = "title"
    copy_overrides = {"active": False}
    list_display = ("title", "uploaded_at", "active")
    list_filter = ("active",)
    search_fields = ("title", "description")
    readonly_fields = ("uploaded_at",)

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "description":
            kwargs["help_text"] = format_html(
                "Puoi usare paragrafi, grassetto e link. Esempio: <code>{}</code>",
                '<a href="/contatti/">Maggiori informazioni</a>',
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)


@admin.register(RobotsSettings)
class RobotsSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        """Consente di ripristinare la configurazione se manca."""
        return super().has_add_permission(request) and not RobotsSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Mantiene il record anche quando vengono rimossi tutti i blocchi."""
        return False
