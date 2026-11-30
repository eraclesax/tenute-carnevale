from django.contrib import admin

from .models import CaratteristicaPost, Commento, Post, ValoreCaratteristicaPost


class ValoreCaratteristicaPostInline(admin.TabularInline):
    model = ValoreCaratteristicaPost
    extra = 0


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "published_at")
    prepopulated_fields = {"slug": ("title",)}
    search_fields = ("title", "body")
    inlines = (ValoreCaratteristicaPostInline,)


admin.site.register(CaratteristicaPost)


@admin.register(Commento)
class CommentoAdmin(admin.ModelAdmin):
    list_display = ("nome_utente", "post", "approvato", "data")
    list_filter = ("approvato",)
    list_editable = ("approvato",)
    list_select_related = ("post",)
    search_fields = ("nome_utente", "email", "post__title")
    autocomplete_fields = ("post",)
