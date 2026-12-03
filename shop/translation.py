from modeltranslation.translator import TranslationOptions, register

from .models import CaratteristicaProdotto, Category, ImmagineProdotto, Product, ValoreCaratteristicaProdotto


@register(Category)
class CategoryTranslation(TranslationOptions):
    fields = ("name",)


@register(Product)
class ProductTranslation(TranslationOptions):
    fields = ("name", "description", "product_type", "seo_title", "seo_description")


@register(ImmagineProdotto)
class ProductImageTranslation(TranslationOptions):
    fields = ("testo_alternativo",)


@register(CaratteristicaProdotto)
class ProductTraitTranslation(TranslationOptions):
    fields = ("nome",)


@register(ValoreCaratteristicaProdotto)
class ProductTraitValueTranslation(TranslationOptions):
    fields = ("valore",)
