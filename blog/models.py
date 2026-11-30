from django.conf import settings
from django.db import models
from django.urls import reverse


class Post(models.Model):
    title = models.CharField("titolo", max_length=220)
    slug = models.SlugField(unique=True, max_length=220)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    excerpt = models.TextField("estratto", blank=True)
    body = models.TextField("testo")
    image = models.ImageField("immagine", upload_to="blog/", blank=True)
    published_at = models.DateTimeField("pubblicazione", null=True, blank=True, db_index=True)

    class Meta:
        ordering = ("-published_at", "-pk")
        verbose_name = "articolo"
        verbose_name_plural = "articoli"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("pages:legacy_post", args=[self.slug])
