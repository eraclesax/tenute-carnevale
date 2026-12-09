from django.urls import path, re_path
from django.views.generic import RedirectView, TemplateView

from blog.views import redirect_legacy_post

from .search import search
from .views import acknowledge_cookies, certificate_download, certificates, contact

app_name = "pages"

urlpatterns = [
    path("", TemplateView.as_view(template_name="pages/home.html"), name="home"),
    path("aglianico-del-vulture/", TemplateView.as_view(template_name="pages/aglianico-del-vulture.html"), name="wine"),
    path("olio-extravergine-oliva-don-felice/", TemplateView.as_view(template_name="pages/olio-extravergine-oliva-don-felice.html"), name="oil"),
    path("chi-siamo/", TemplateView.as_view(template_name="pages/chi-siamo.html"), name="about"),
    re_path(
        r"^olio-extravergine-oliva-don-felice-2/?$",
        RedirectView.as_view(pattern_name="pages:about", permanent=True, query_string=True),
    ),
    path("il-territorio/", TemplateView.as_view(template_name="pages/il-territorio.html"), name="territory"),
    path("contatti/", contact, name="contact"),
    path("certificati/", certificates, name="certificates"),
    path("certificati/<int:pk>/download/", certificate_download, name="certificate_download"),
    path("cookie/", TemplateView.as_view(template_name="pages/cookies.html"), name="cookies"),
    path("cookie/presa-visione/", acknowledge_cookies, name="acknowledge_cookies"),
    path("cerca/", search, name="search"),
    path("<slug:slug>/", redirect_legacy_post, name="legacy_post"),
]
