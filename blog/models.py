from django.conf import settings
from django.db import models
from django.urls import reverse


class Topic(models.Model):
    name = models.CharField("nome", max_length=120)
    slug = models.SlugField(unique=True, max_length=120)

    class Meta:
        ordering = ("name", "pk")

    def __str__(self):
        return self.name


class Post(models.Model):
    title = models.CharField("titolo", max_length=220)
    slug = models.SlugField(unique=True, max_length=220)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="posts")
    related_posts = models.ManyToManyField("self", verbose_name="articoli correlati", blank=True)
    likes = models.PositiveIntegerField("mi piace", default=0, editable=False)
    shares = models.PositiveIntegerField("condivisioni", default=0, editable=False)
    excerpt = models.TextField("estratto", blank=True)
    seo_title = models.CharField(
        "titolo SEO", max_length=120, blank=True,
        help_text="Se vuoto, usa il titolo standard nella lingua della pagina.",
    )
    seo_description = models.CharField(
        "descrizione SEO", max_length=160, blank=True,
        help_text="Se vuota, ricava una breve descrizione dal contenuto della pagina.",
    )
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


class PostImage(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="body_images")
    image = models.ImageField("file immagine", upload_to="blog/articles/")

    class Meta:
        ordering = ("pk",)
        verbose_name = "immagine nel testo"
        verbose_name_plural = "immagini nel testo"

    def __str__(self):
        return self.image.name


class PostLike(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    visitor = models.UUIDField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("post", "user"), name="unique_blog_post_like"),
            models.UniqueConstraint(fields=("post", "visitor"), name="unique_blog_guest_like"),
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, visitor__isnull=True)
                    | models.Q(user__isnull=True, visitor__isnull=False)
                ),
                name="blog_like_has_one_identity",
            ),
        ]


class PostShare(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE)
    visitor = models.UUIDField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("post", "visitor"), name="unique_blog_post_share"),
        ]


class Commento(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="commenti")
    data = models.DateTimeField(auto_now_add=True)
    descrizione = models.TextField("commento", max_length=4000)
    foto = models.ImageField(upload_to="comments/", blank=True)
    nome_utente = models.CharField(max_length=120)
    email = models.EmailField()
    approvato = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ("-data", "-pk")
        verbose_name = "commento"
        verbose_name_plural = "commenti"

    def __str__(self):
        return f"{self.nome_utente} · {self.post}"
