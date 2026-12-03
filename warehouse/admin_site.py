from django.contrib.admin import AdminSite
from django.urls import path, reverse

from .views import can_manage_stock, stock_view


class WarehouseAdminSite(AdminSite):
    def get_urls(self):
        """Restituisce le rotte admin includendo impostazioni e magazzino."""
        return [
            path("settings/", self.admin_view(self.app_index), {"app_label": "settings"}, name="settings_index"),
            path("warehouse/", self.admin_view(self.warehouse), name="warehouse_stock"),
        ] + super().get_urls()

    def get_app_list(self, request, app_label=None):
        """Restituisce le app admin visibili nella richiesta, raggruppando impostazioni e magazzino secondo i permessi."""
        apps = super().get_app_list(request, None if app_label == "settings" else app_label)
        settings_models = {
            ("shop", "OrderSettings"): "Ordini e pagamenti",
            ("mail", "NotificationSettings"): "Notifiche",
            ("pages", "RobotsSettings"): "robots.txt",
        }
        grouped = {}
        for app in apps:
            remaining = []
            for model in app["models"]:
                key = (app["app_label"], model["object_name"])
                if key in settings_models:
                    grouped[key] = {**model, "name": settings_models[key]}
                else:
                    remaining.append(model)
            app["models"] = remaining
        apps = [app for app in apps if app["models"]]
        settings_apps = [{
            "name": "Impostazioni",
            "app_label": "settings",
            "app_url": reverse(f"{self.name}:settings_index"),
            "has_module_perms": True,
            "models": [grouped[key] for key in settings_models if key in grouped],
        }] if grouped else []
        if app_label == "settings":
            return settings_apps
        if app_label is None:
            apps.extend(settings_apps)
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
