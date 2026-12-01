import re
from html import unescape

from django.core.paginator import Paginator
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.http import require_safe

from blog.models import Post
from shop.models import Product


PUBLIC_PAGES = {
    "home": "home",
    "wine": "aglianico-del-vulture",
    "oil": "olio-extravergine-oliva-don-felice",
    "about": "chi-siamo",
    "territory": "il-territorio",
    "contact": "contatti",
    "certificates": "certificates",
    "cookies": "cookies",
}


def plain_text(html):
    """Estrae testo senza tag e normalizza gli spazi per ricerca e risultati."""
    html = re.sub(r"</(?:p|h[1-6]|li|div|section)>|<br\s*/?>", " ", html, flags=re.I)
    return " ".join(unescape(strip_tags(html)).split())


def public_documents():
    """Produce titolo, URL e testo delle pagine istituzionali e dei contenuti pubblici."""
    for route, template in PUBLIC_PAGES.items():
        html = render_to_string(f"pages/{template}.html", {"csrf_token": "NOTPROVIDED"})
        main = html.split('<main id="contenuto">', 1)[1].split("</main>", 1)[0]
        heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", main, flags=re.S)
        yield plain_text(heading[1]), reverse(f"pages:{route}"), plain_text(main)

    for product in Product.objects.filter(active=True).iterator():
        yield product.name, product.get_absolute_url(), plain_text(f"{product.product_type} {product.description}")
    for post in Post.objects.filter(published_at__lte=timezone.now()).iterator():
        yield post.title, post.get_absolute_url(), plain_text(f"{post.excerpt} {post.body}")


def excerpt(text, match):
    """Restituisce un breve estratto a partire dal contesto della prima corrispondenza."""
    start = max(0, match.start() - 65) if match else 0
    if start:
        space = text.rfind(" ", 0, start)
        if space >= 0:
            start = space + 1
    end = max(start + 210, match.end() + 35) if match else 210
    if end < len(text):
        space = text.find(" ", end)
        if space >= 0:
            end = space
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


@require_safe
def search(request):
    query = " ".join(request.GET.get("q", "")[:120].split())
    title_results = []
    text_results = []
    if query:
        pattern = re.compile(re.escape(query), re.I)
        for title, url, text in public_documents():
            title_match = pattern.search(title)
            body_match = pattern.search(text)
            if title_match or body_match:
                result = {"title": title, "url": url, "excerpt": excerpt(text, body_match)}
                (title_results if title_match else text_results).append(result)
    page = Paginator(title_results + text_results, 12).get_page(request.GET.get("page"))
    return render(request, "pages/search.html", {"query": query, "page_obj": page})
