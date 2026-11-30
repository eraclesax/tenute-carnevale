from modeltranslation.admin import TranslationAdmin


class LocalizedContentAdmin(TranslationAdmin):
    class Media:
        js = ("site/admin-languages.js",)
        css = {"all": ("site/admin-languages.css",)}
