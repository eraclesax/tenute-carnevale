from django.contrib import admin
from django.utils.html import escape, format_html

from config.translation_admin import LocalizedContentAdmin

from config.admin_copy import CopyObjectAdminMixin

from .models import Commento, Post, PostImage, Topic


@admin.register(Topic)
class TopicAdmin(CopyObjectAdminMixin, LocalizedContentAdmin):
    copy_name_field = "name"
    prepopulated_fields = {"slug": ("name",)}


class PostImageInline(admin.StackedInline):
    model = PostImage
    extra = 0
    fields = ("image", "html_snippet")
    readonly_fields = ("html_snippet",)

    @admin.display(description="HTML da copiare nel testo")
    def html_snippet(self, image):
        """Genera un esempio di figura con l’URL del file caricato."""
        if image is None or not image.pk:
            return "Salva l’articolo per ottenere l’indirizzo dell’immagine e il codice HTML."
        snippet = format_html(
            '<figure class="image-block image-center">\n'
            '  <img src="{}" alt="">\n'
            '  <figcaption>Didascalia</figcaption>\n'
            '</figure>',
            image.image.url,
        )
        return format_html('<textarea readonly rows="4" cols="72">{}</textarea>', escape(snippet))


@admin.register(Post)
class PostAdmin(CopyObjectAdminMixin, LocalizedContentAdmin):
    copy_name_field = "title"
    copy_overrides = {"published_at": None, "likes": 0, "shares": 0}
    copy_children = ("body_images",)
    list_display = ("title", "author", "topic", "published_at", "likes", "shares")
    list_filter = ("topic", "published_at")
    list_select_related = ("author", "topic")
    prepopulated_fields = {"slug": ("title",)}
    search_fields = ("title", "body")
    readonly_fields = ("likes", "shares")
    filter_horizontal = ("related_posts",)
    inlines = (PostImageInline,)

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        original_field = getattr(db_field, "translated_field", db_field)
        if original_field.name == "excerpt":
            kwargs["help_text"] = format_html(
                "Descrizione pubblica nella lista del blog. Accetta paragrafi, grassetto e link. Esempio: <code>{}</code>",
                '<a href="/contatti/">Contattaci</a>',
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)


@admin.register(Commento)
class CommentoAdmin(admin.ModelAdmin):
    list_display = ("nome_utente", "post", "approvato", "data")
    list_filter = ("approvato",)
    list_editable = ("approvato",)
    list_select_related = ("post",)
    search_fields = ("nome_utente", "email", "post__title")
    autocomplete_fields = ("post",)
