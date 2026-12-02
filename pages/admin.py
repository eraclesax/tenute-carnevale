from django.contrib import admin

from .models import Certificate


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("title", "uploaded_at", "active")
    list_filter = ("active",)
    search_fields = ("title", "description")
    readonly_fields = ("uploaded_at",)
