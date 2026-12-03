from modeltranslation.translator import TranslationOptions, register

from .models import Post, Topic


@register(Post)
class PostTranslation(TranslationOptions):
    fields = ("title", "excerpt", "body", "seo_title", "seo_description")


@register(Topic)
class TopicTranslation(TranslationOptions):
    fields = ("name",)
