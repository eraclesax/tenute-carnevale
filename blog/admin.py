from django.contrib import admin

from config.translation_admin import LocalizedContentAdmin

from .models import Commento, Post, Topic


@admin.register(Topic)
class TopicAdmin(LocalizedContentAdmin):
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Post)
class PostAdmin(LocalizedContentAdmin):
    list_display = ("title", "author", "topic", "published_at", "likes", "shares")
    list_filter = ("topic", "published_at")
    list_select_related = ("author", "topic")
    prepopulated_fields = {"slug": ("title",)}
    search_fields = ("title", "body")
    readonly_fields = ("likes", "shares")
    filter_horizontal = ("related_posts",)


@admin.register(Commento)
class CommentoAdmin(admin.ModelAdmin):
    list_display = ("nome_utente", "post", "approvato", "data")
    list_filter = ("approvato",)
    list_editable = ("approvato",)
    list_select_related = ("post",)
    search_fields = ("nome_utente", "email", "post__title")
    autocomplete_fields = ("post",)
