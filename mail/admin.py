import uuid

from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html

from .models import Mail


@admin.register(Mail)
class MailAdmin(admin.ModelAdmin):
    actions = ("send_selected", "duplicate_selected")
    list_display = ("pk", "to", "subject_text", "creation_date", "sent", "retry", "preview")
    list_filter = ("sent",)
    search_fields = ("subject_text",)
    ordering = ("-pk",)
    readonly_fields = ("sent", "creation_date", "end_date", "retry", "uuid", "rendered", "sending_since")

    @admin.display(description="Anteprima")
    def preview(self, obj):
        """Restituisce il link HTML all’anteprima dell’email ricevuta."""
        return format_html('<a href="{}">Apri</a>', reverse("mail:render", args=[obj.uuid]))

    @admin.action(description="Invia le email selezionate in coda", permissions=["change"])
    def send_selected(self, request, queryset):
        """Invia le email selezionate ancora in coda e comunica il conteggio nella richiesta admin."""
        sent = sum(message.send() for message in queryset.filter(sent=False))
        self.message_user(request, f"Email inviate: {sent}.", level=messages.INFO)

    @admin.action(description="Duplica le email selezionate", permissions=["add"])
    def duplicate_selected(self, request, queryset):
        """Crea copie in coda delle email selezionate nell’admin."""
        for message in queryset:
            message.pk = None
            message.uuid = uuid.uuid4()
            message.sent = False
            message.end_date = None
            message.sending_since = None
            message.retry = 0
            message.rendered = False
            message.save()
