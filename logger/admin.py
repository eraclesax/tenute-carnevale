from django.contrib import admin

from .models import Logger, LoggerMessage, WebRequest


@admin.register(Logger)
class LoggerAdmin(admin.ModelAdmin):
    list_filter = ("level", "user", "entity", "date")
    list_display = ("log_id", "level", "user", "entity", "date", "custom_message")
    list_select_related = ("user",)
    readonly_fields = tuple(field.name for field in Logger._meta.fields)

    def has_add_permission(self, request):
        """Restituisce False per impedire la creazione manuale di record dalla pagina admin richiesta."""
        return False


admin.site.register(LoggerMessage)


@admin.register(WebRequest)
class WebRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "method", "path", "remote_addr", "user")
    list_select_related = ("user",)
    readonly_fields = tuple(field.name for field in WebRequest._meta.fields)

    def has_add_permission(self, request):
        """Restituisce False per impedire la creazione manuale di record dalla pagina admin richiesta."""
        return False
