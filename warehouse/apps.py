from django.apps import AppConfig
from django.contrib.admin.apps import AdminConfig


class WarehouseConfig(AppConfig):
    name = "warehouse"


class WarehouseAdminConfig(AdminConfig):
    default_site = "warehouse.admin_site.WarehouseAdminSite"
