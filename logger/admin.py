from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Max, Window
from django.db.models.functions import RowNumber
from django.http import Http404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.views.decorators.http import require_safe

from config.geoip import parse_ip

from .models import Logger, LoggerMessage, VisitorRequest, WebRequest


class BulkLogAdmin(admin.ModelAdmin):
    actions = ("delete_in_batches",)
    show_full_result_count = False

    def get_actions(self, request):
        """Sostituisce la cancellazione standard con una conferma senza elenco di oggetti."""
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def has_add_permission(self, request):
        return False

    @admin.action(permissions=["delete"], description="Elimina selezione a blocchi")
    def delete_in_batches(self, request, queryset):
        """Conferma con un conteggio e cancella al massimo 500 record primari alla volta."""
        if request.POST.get("confirm_delete") != "1":
            select_across = request.POST.get("select_across") == "1"
            upper_pk = queryset.aggregate(upper=Max("pk"))["upper"]
            selection = ["0"] if select_across else request.POST.getlist(ACTION_CHECKBOX_NAME)
            return TemplateResponse(request, "admin/logger/delete_many.html", {
                **self.admin_site.each_context(request),
                "title": "Conferma eliminazione",
                "opts": self.model._meta,
                "count": queryset.filter(pk__lte=upper_pk).count() if upper_pk is not None else 0,
                "selection": selection,
                "select_across": int(select_across),
                "upper_pk": upper_pk,
                "cascades_to_logs": self.model is WebRequest,
            })

        upper_pk = request.POST.get("upper_pk", "")
        if not upper_pk.isascii() or not upper_pk.isdecimal() or len(upper_pk) > 19:
            raise PermissionDenied
        queryset = queryset.filter(pk__lte=int(upper_pk))
        removed = 0
        while ids := list(queryset.order_by("pk").values_list("pk", flat=True).distinct()[:500]):
            count, _ = queryset.filter(pk__in=ids).delete()
            removed += count
        self.message_user(request, f"Record eliminati: {removed}.", messages.SUCCESS)


@admin.register(Logger)
class LoggerAdmin(BulkLogAdmin):
    list_filter = ("level", "user", "entity", "date")
    list_display = ("log_id", "level", "user", "entity", "date", "custom_message")
    list_select_related = ("user",)
    readonly_fields = tuple(field.name for field in Logger._meta.fields)


admin.site.register(LoggerMessage)


class RequestAdmin(BulkLogAdmin):
    list_display = ("time", "method", "path", "remote_addr", "ip_country", "ip_region", "user")
    list_filter = ("method", "time")
    search_fields = ("path", "user__username")
    list_select_related = ("user",)
    ordering = ("-time", "-pk")
    readonly_fields = tuple(field.name for field in WebRequest._meta.fields)


@admin.register(WebRequest)
class WebRequestAdmin(RequestAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_activity=False)

    def has_delete_permission(self, request, obj=None):
        """Richiede anche il permesso sui log eliminati a cascata."""
        return super().has_delete_permission(request, obj) and request.user.has_perm("logger.delete_logger")


@admin.register(VisitorRequest)
class VisitorRequestAdmin(RequestAdmin):
    list_display = ("time", "method", "path", "status_code", "ip_link", "ip_country", "ip_region", "user")
    list_filter = ("method", "status_code", "time")
    change_list_template = "admin/logger/visitor_changelist.html"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_activity=True)

    def get_urls(self):
        return [
            path("itinerari/", self.admin_site.admin_view(self.itineraries), name="logger_visitorrequest_itineraries"),
        ] + super().get_urls()

    @admin.display(description="Indirizzo IP", ordering="remote_addr")
    def ip_link(self, obj):
        if obj.remote_addr:
            url = reverse("admin:logger_visitorrequest_itineraries", current_app=self.admin_site.name)
            return format_html('<a href="{}?ip={}">{}</a>', url, obj.remote_addr, obj.remote_addr)
        return None

    @method_decorator(require_safe)
    def itineraries(self, request):
        """Mostra gli IP osservati o la sequenza delle richieste attribuite all’IP selezionato."""
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        entries = self.get_queryset(request)
        ip = request.GET.get("ip")
        if ip is not None:
            address = parse_ip(ip)
            if address is None:
                raise Http404
            ip = str(address)
            entries = entries.filter(remote_addr=ip).order_by("time", "pk")
        else:
            entries = entries.exclude(remote_addr=None).annotate(
                requests=Window(Count("pk"), partition_by="remote_addr"),
                newest=Window(
                    RowNumber(), partition_by="remote_addr", order_by=(F("time").desc(), F("pk").desc()),
                ),
            ).filter(newest=1).order_by("-time", "remote_addr")

        request.current_app = self.admin_site.name
        return TemplateResponse(request, "admin/logger/itineraries.html", {
            **self.admin_site.each_context(request),
            "title": "Itinerari per IP",
            "ip": ip,
            "page": Paginator(entries, 100).get_page(request.GET.get("page")),
        })
