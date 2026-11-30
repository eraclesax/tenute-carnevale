from io import BytesIO
from uuid import uuid4

from django import forms
from django.core.files.base import ContentFile
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps, UnidentifiedImageError


class PublicPhotoField(forms.ImageField):
    def to_python(self, data):
        if data is not None and data.size > 5 * 1024 * 1024:
            raise forms.ValidationError(_("La foto può pesare al massimo 5 MB."))
        upload = super().to_python(data)
        if upload is None:
            return None
        try:
            with Image.open(upload) as source:
                if source.width * source.height > 24_000_000:
                    raise forms.ValidationError(_("La foto può avere al massimo 24 megapixel."))
                photo = ImageOps.exif_transpose(source).convert("RGB")
                photo.thumbnail((1600, 1600))
                output = BytesIO()
                photo.save(output, "JPEG", quality=85)
        except (OSError, Image.DecompressionBombError, UnidentifiedImageError) as exc:
            raise forms.ValidationError(_("La foto non è valida.")) from exc
        return ContentFile(output.getvalue(), name=f"{uuid4().hex}.jpg")
