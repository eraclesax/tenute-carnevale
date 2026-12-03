from django import template

from pages.seo import page_metadata


register = template.Library()
register.simple_tag(takes_context=True)(page_metadata)
