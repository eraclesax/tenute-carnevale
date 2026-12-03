from urllib.parse import urlencode, urljoin
from xml.etree import ElementTree

from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import get_language, override
from django.views.decorators.http import require_safe

from blog.models import Post
from shop.models import Category, Product

from .search import PUBLIC_PAGES


STATIC_ROUTES = (*[f"pages:{name}" for name in PUBLIC_PAGES], "shop:catalog", "blog:list")
INDEXABLE_ROUTES = {*STATIC_ROUTES, "shop:category", "shop:product", "pages:legacy_post", "blog:detail"}
SITEMAP_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"


def public_url(path):
    """Costruisce l’URL assoluto usando il dominio pubblico configurato."""
    return urljoin(settings.FULL_URL, path)


def language_urls(route, kwargs=None, query=""):
    """Restituisce gli URL equivalenti di una pagina per tutte le lingue del sito."""
    urls = {}
    for language, _ in settings.LANGUAGES:
        with override(language):
            urls[language] = public_url(reverse(route, kwargs=kwargs) + query)
    return urls


def page_metadata(context):
    """Restituisce canonical e alternate per le pagine indicizzabili, o noindex per le altre."""
    request = context.get("request")
    match = request.resolver_match if request else None
    if not match or match.view_name not in INDEXABLE_ROUTES:
        return {"noindex": True}

    route, kwargs = match.view_name, match.kwargs
    query = ""
    if route == "blog:detail":
        route = "pages:legacy_post"
    elif route == "shop:catalog" and (category := context.get("category")):
        route, kwargs = "shop:category", {"slug": category.slug}
    elif route == "blog:list" and not (request.GET.get("topic") or request.GET.get("date")):
        page = context.get("page_obj")
        if page and page.number > 1:
            query = "?" + urlencode({"page": page.number})

    urls = language_urls(route, kwargs, query)
    default_url = urls[settings.LANGUAGE_CODE]
    return {"canonical": urls.get(get_language(), default_url), "alternates": urls, "default_url": default_url}


@require_safe
def sitemap(request):
    """Serve l’elenco XML delle pagine pubbliche, dei prodotti attivi e degli articoli pubblicati."""
    routes: list[tuple[str, dict[str, str] | None]] = [(name, None) for name in STATIC_ROUTES]
    routes.extend(("shop:category", {"slug": slug}) for slug in Category.objects.values_list("slug", flat=True))
    routes.extend(("shop:product", {"slug": slug}) for slug in Product.objects.filter(active=True).values_list("slug", flat=True))
    routes.extend(
        ("pages:legacy_post", {"slug": slug})
        for slug in Post.objects.filter(published_at__lte=timezone.now()).values_list("slug", flat=True)
    )
    root = ElementTree.Element("urlset", xmlns=SITEMAP_NAMESPACE)
    for route, kwargs in routes:
        for location in language_urls(route, kwargs).values():
            ElementTree.SubElement(ElementTree.SubElement(root, "url"), "loc").text = location
    return HttpResponse(ElementTree.tostring(root, encoding="utf-8", xml_declaration=True), content_type="application/xml")


@require_safe
def robots(request):
    """Indica ai crawler dove trovare la sitemap e chiude le rotte amministrative."""
    return HttpResponse(
        f"User-agent: *\nDisallow: /admin/\nDisallow: /mail/\n\nSitemap: {public_url(reverse('sitemap'))}\n",
        content_type="text/plain; charset=utf-8",
    )
