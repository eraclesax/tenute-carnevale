from django.contrib.admin import AdminSite
from django.urls import path

from .views import can_manage_stock, stock_view


class WarehouseAdminSite(AdminSite):
    index_template = "warehouse/admin_index.html"

    def get_urls(self):
        return [
            path("warehouse/", self.admin_view(self.warehouse), name="warehouse_stock"),
        ] + super().get_urls()

    def each_context(self, request):
        return {
            **super().each_context(request),
            "can_manage_stock": can_manage_stock(request.user),
        }

    def warehouse(self, request):
        return stock_view(request, self)
