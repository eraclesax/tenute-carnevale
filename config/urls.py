from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from pages.seo import robots, sitemap
from pages.views import GOOGLE_VERIFICATION_FILENAME, google_site_verification, switch_language
from shop.stripe_checkout import stripe_webhook

urlpatterns = [
    path(GOOGLE_VERIFICATION_FILENAME, google_site_verification, name="google_site_verification"),
    path("robots.txt", robots, name="robots"),
    path("sitemap.xml", sitemap, name="sitemap"),
    path("admin/", admin.site.urls),
    path("stripe/webhook/", stripe_webhook, name="stripe_webhook"),
    path("mail/", include("mail.urls")),
    path("i18n/setlang/", switch_language, name="set_language"),
]
urlpatterns += i18n_patterns(
    path("mio-account/", include("accounts.urls")),
    path("blog/", include("blog.urls")),
    path("", include("shop.urls")),
    path("", include("pages.urls")),
    prefix_default_language=False,
)
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
