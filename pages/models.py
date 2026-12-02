from django.core.validators import FileExtensionValidator
from django.db import models


class Certificate(models.Model):
    title = models.CharField("titolo", max_length=200)
    description = models.TextField("descrizione")
    file = models.FileField("documento PDF", upload_to="certificates/", validators=[FileExtensionValidator(["pdf"])])
    uploaded_at = models.DateTimeField("data di caricamento", auto_now_add=True)
    active = models.BooleanField("attivo", default=True)

    class Meta:
        ordering = ("-uploaded_at", "-pk")
        verbose_name = "certificato"
        verbose_name_plural = "certificati"

    def __str__(self):
        return self.title
