from django.contrib.admin import AdminSite
from django.urls import path, reverse

from .views import can_manage_stock, stock_view


class WarehouseAdminSite(AdminSite):
    def get_urls(self):
        """Restituisce le rotte admin includendo quella per la gestione del magazzino."""
        return [
            path("warehouse/", self.admin_view(self.warehouse), name="warehouse_stock"),
        ] + super().get_urls()

    def get_app_list(self, request, app_label=None):
        """Restituisce le app admin visibili nella richiesta, includendo il magazzino per gli utenti autorizzati."""
        apps = super().get_app_list(request, app_label)
        if app_label is None and can_manage_stock(request.user):
            url = reverse(f"{self.name}:warehouse_stock")
            apps.append({
                "name": "Magazzino",
                "app_label": "warehouse",
                "app_url": url,
                "has_module_perms": True,
                "models": [{
                    "name": "Gestisci le quantità in magazzino",
                    "object_name": "Stock",
                    "admin_url": url,
                    "view_only": False,
                }],
            })
            apps.sort(key=lambda app: app["name"].lower())
        return apps

    def warehouse(self, request):
        return stock_view(request, self)
