import re

import nh3
from django import template
from django.utils.html import linebreaks
from django.utils.safestring import mark_safe

register = template.Library()

cleaner = nh3.Cleaner(
    tags={
        "a", "b", "blockquote", "br", "code", "div", "em", "h2", "h3", "h4", "h5",
        "hr", "i", "li", "mark", "ol", "p", "s", "small", "span", "strong", "sub",
        "sup", "u", "ul",
    },
    clean_content_tags={"script", "style", "iframe", "object", "template"},
    attributes={"*": {"style"}, "a": {"href", "title"}},
    url_schemes={"http", "https", "mailto", "tel"},
    filter_style_properties={"color", "background-color", "font-weight", "font-style", "text-align", "text-decoration"},
)


@register.filter
def editorial_html(value):
    """Converte il testo semplice in paragrafi e restituisce solo HTML e stili consentiti."""
    value = str(value or "")
    if not re.search(r"</?[a-zA-Z][\w-]*(?:\s|/?>)", value):
        value = linebreaks(value, autoescape=True)
    return mark_safe(cleaner.clean(value))
