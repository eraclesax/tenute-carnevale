import json

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from pages.seo import detail_description, detail_schema, localized_seo_value, page_metadata


register = template.Library()
register.simple_tag(takes_context=True)(page_metadata)
register.simple_tag(takes_context=True)(detail_description)
register.filter("localized_seo_value", localized_seo_value)


@register.simple_tag(takes_context=True)
def structured_data(context):
    """Serializza i dati strutturati evitando che il contenuto chiuda il tag script."""
    data = detail_schema(context)
    if not data:
        return ""
    payload = json.dumps(data).replace("<", r"\u003C").replace(">", r"\u003E").replace("&", r"\u0026")
    return format_html('<script type="application/ld+json">{}</script>', mark_safe(payload))
