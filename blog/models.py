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


class CaratteristicaPost(models.Model):
    nome = models.CharField(max_length=120, unique=True)

    class Meta:
        ordering = ("nome",)
        verbose_name = "caratteristica articolo"
        verbose_name_plural = "caratteristiche articolo"

    def __str__(self):
        return self.nome


class ValoreCaratteristicaPost(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="caratteristiche")
    caratteristica = models.ForeignKey(CaratteristicaPost, on_delete=models.PROTECT)
    valore = models.TextField()

    class Meta:
        ordering = ("caratteristica__nome",)
        verbose_name = "valore della caratteristica"
        verbose_name_plural = "valori delle caratteristiche"
        constraints = [
            models.UniqueConstraint(fields=("post", "caratteristica"), name="caratteristica_unica_per_post"),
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
