import re

import nh3
from django import template
from django.utils.html import linebreaks
from django.utils.safestring import mark_safe

register = template.Library()

BLOCKED_CONTENT = {"script", "style", "iframe", "object", "template"}
SAFE_STYLES = {"color", "background-color", "font-weight", "font-style", "text-align", "text-decoration"}
SAFE_SCHEMES = {"http", "https", "mailto", "tel"}

cleaner = nh3.Cleaner(
    tags={
        "a", "b", "blockquote", "br", "code", "div", "em", "h2", "h3", "h4", "h5",
        "hr", "i", "li", "mark", "ol", "p", "s", "small", "span", "strong", "sub",
        "sup", "u", "ul",
    },
    clean_content_tags=BLOCKED_CONTENT,
    attributes={"*": {"style"}, "a": {"href", "title"}},
    url_schemes=SAFE_SCHEMES,
    filter_style_properties=SAFE_STYLES,
)


IMAGE_CLASSES = {"image-block", "image-wrap", "image-left", "image-center", "image-right"}
blog_cleaner = nh3.Cleaner(
    tags=nh3.ALLOWED_TAGS | {"tfoot"},
    clean_content_tags=BLOCKED_CONTENT,
    attributes={
        **nh3.ALLOWED_ATTRIBUTES,
        "*": {"style"},
        "a": nh3.ALLOWED_ATTRIBUTES["a"] | {"title"},
        "img": nh3.ALLOWED_ATTRIBUTES["img"] | {"loading"},
    },
    allowed_classes={"figure": IMAGE_CLASSES, "img": IMAGE_CLASSES},
    url_schemes=SAFE_SCHEMES,
    filter_style_properties=SAFE_STYLES,
)


def render_editorial_markup(value, sanitizer):
    """Converte il testo semplice in paragrafi e applica il profilo HTML richiesto."""
    value = str(value or "")
    if not re.search(r"</?[a-zA-Z][\w-]*(?:\s|/?>)", value):
        value = linebreaks(value, autoescape=True)
    return mark_safe(sanitizer.clean(value))


@register.filter
def editorial_html(value):
    """Restituisce il testo editoriale con la formattazione di base."""
    return render_editorial_markup(value, cleaner)


@register.filter
def blog_article_html(value):
    """Restituisce il corpo dell’articolo con i tag editoriali standard e le immagini."""
    return render_editorial_markup(value, blog_cleaner)
