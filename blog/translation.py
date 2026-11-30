from modeltranslation.translator import TranslationOptions, register

from .models import CaratteristicaPost, Post, ValoreCaratteristicaPost


@register(Post)
class PostTranslation(TranslationOptions):
    fields = ("title", "excerpt", "body")


@register(CaratteristicaPost)
class PostTraitTranslation(TranslationOptions):
    fields = ("nome",)


@register(ValoreCaratteristicaPost)
class PostTraitValueTranslation(TranslationOptions):
    fields = ("valore",)
