from django.urls import path

from .views import render_mail

app_name = "mail"

urlpatterns = [
    path("render/<uuid:uuid>/", render_mail, name="render"),
]
