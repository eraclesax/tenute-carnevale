from django.urls import path
from django.views.generic import TemplateView

from blog.views import PostDetail

from .views import acknowledge_cookies, contact

app_name = "pages"

urlpatterns = [
    path("", TemplateView.as_view(template_name="pages/home.html"), name="home"),
    path("aglianico-del-vulture/", TemplateView.as_view(template_name="pages/aglianico-del-vulture.html"), name="wine"),
    path("olio-extravergine-oliva-don-felice/", TemplateView.as_view(template_name="pages/olio-extravergine-oliva-don-felice.html"), name="oil"),
    path("olio-extravergine-oliva-don-felice-2/", TemplateView.as_view(template_name="pages/olio-extravergine-oliva-don-felice-2.html"), name="estate"),
    path("il-territorio/", TemplateView.as_view(template_name="pages/il-territorio.html"), name="territory"),
    path("contatti/", contact, name="contact"),
    path(
        "certificati/",
        TemplateView.as_view(template_name="pages/certificates.html", extra_context={"certificates": ()}),
        name="certificates",
    ),
    path("cookie/", TemplateView.as_view(template_name="pages/cookies.html"), name="cookies"),
    path("cookie/presa-visione/", acknowledge_cookies, name="acknowledge_cookies"),
    path("<slug:slug>/", PostDetail.as_view(), name="legacy_post"),
]
