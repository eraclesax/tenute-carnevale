from urllib.parse import urlencode, urljoin
from xml.etree import ElementTree

from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.text import Truncator
from django.utils.translation import get_language, override
from django.views.decorators.http import require_safe

from modeltranslation.utils import build_localized_fieldname, get_language as get_content_language

from blog.models import Post
from shop.models import Category, Product

from .models import DEFAULT_BLOCKED_BOTS, RobotsSettings
from .search import PUBLIC_PAGES, plain_text
from .templatetags.editorial_text import editorial_html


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
    """Serve le direttive generali, i blocchi configurati e l’URL della sitemap."""
    blocked_bots = RobotsSettings.objects.filter(pk=1).values_list("blocked_bots", flat=True).first()
    if blocked_bots is None:
        blocked_bots = DEFAULT_BLOCKED_BOTS
    groups = ["User-agent: *\nDisallow: /admin/\nDisallow: /mail/"]
    seen = set()
    for line in blocked_bots.splitlines():
        bot = line.strip()
        if bot and bot.casefold() not in seen:
            groups.append(f"User-agent: {bot}\nDisallow: /")
            seen.add(bot.casefold())
    groups.append(f"Sitemap: {public_url(reverse('sitemap'))}")
    return HttpResponse("\n\n".join(groups) + "\n", content_type="text/plain; charset=utf-8")



def breadcrumbs(context):
    """Restituisce il percorso di navigazione per i dati strutturati."""
    request = context.get("request")
    match = request.resolver_match if request else None
    if not match:
        return []
    if match.view_name == "shop:product" and (product := context.get("product")):
        parent = ("Shop", reverse("shop:catalog"))
        current = (product.name, product.get_absolute_url())
    elif match.view_name in {"blog:detail", "pages:legacy_post"} and (post := context.get("post")):
        parent = ("Blog", reverse("blog:list"))
        current = (post.title, post.get_absolute_url())
    else:
        return []
    return [("Home", reverse("pages:home")), parent, current]


def localized_seo_value(item, field):
    """Restituisce il valore SEO della lingua corrente, lasciando al chiamante il fallback."""
    return (getattr(item, build_localized_fieldname(field, get_content_language()), "") or "").strip()


def detail_description(context):
    """Ricava una descrizione breve dal contenuto localizzato della scheda o dell’articolo."""
    item = context.get("product") or context.get("post")
    if item and (description := localized_seo_value(item, "seo_description")):
        return description
    if product := context.get("product"):
        text = plain_text(editorial_html(product.description))
    elif post := context.get("post"):
        text = plain_text(editorial_html(post.excerpt)) or plain_text(editorial_html(post.body))
    else:
        return ""
    return Truncator(text).chars(160)


def detail_schema(context):
    """Restituisce i dati Schema.org del percorso e dell’eventuale scheda prodotto."""
    trail = breadcrumbs(context)
    if not trail:
        return {}
    nodes: list[dict[str, object]] = [{
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": position, "name": label, "item": public_url(path)}
            for position, (label, path) in enumerate(trail, 1)
        ],
    }]
    if product := context.get("product"):
        nodes.append(product_schema(product, context.get("gallery_images", ())))
    return {"@context": "https://schema.org", "@graph": nodes}


def product_schema(product, gallery_images) -> dict[str, object]:
    """Descrive il prodotto, la disponibilità e l’eventuale prezzo pubblico uniforme."""
    location = public_url(product.get_absolute_url())
    offer = {
        "@type": "Offer",
        "url": location,
        "availability": "https://schema.org/InStock" if product.purchasable_quantity else "https://schema.org/OutOfStock",
    }
    # Dichiara il prezzo quando è visibile e tutte le fasce usano lo stesso importo.
    if (
        product.purchasable_quantity and product.unit_price == product.price
        and not product.prezzi_per_fascia.exclude(importo=product.price).exists()
    ):
        offer.update(price=format(product.unit_price, ".2f"), priceCurrency="EUR")

    data: dict[str, object] = {"@type": "Product", "name": product.name, "url": location, "offers": offer}
    if description := plain_text(editorial_html(product.description)):
        data["description"] = description
    images = [public_url(image.immagine.url) for image in gallery_images if image.immagine]
    if not images and product.thumbnail:
        images = [public_url(product.thumbnail.url)]
    if images:
        data["image"] = list(dict.fromkeys(images))
    if product.sku:
        data["sku"] = product.sku
    return data
