import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.db import models
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.utils import timezone

from logger.utils import add_log


class Mail(models.Model):

    ## Auto Fields
    id = models.AutoField(primary_key=True, verbose_name='Mail ID')
    sent = models.BooleanField(default=False, verbose_name='Inviata')
    creation_date = models.DateTimeField(auto_now_add=True, blank=True, verbose_name='Data di creazione')
    end_date = models.DateTimeField(null=True, blank=True, verbose_name='Data di invio')
    uuid = models.UUIDField(default=uuid.uuid4, editable=False)
    sending_since = models.DateTimeField(null=True, blank=True, editable=False)
    rendered = models.BooleanField(default=False, verbose_name='Renderizzata')
    ## Setting fields
    retry = models.IntegerField(null=True, blank=True, default=0, verbose_name='Numero di tentativi')
    ## Email fields
    from_email = models.CharField(verbose_name='From email',max_length=255, null=True, blank=True,)
    reply_to = models.CharField(verbose_name='Reply to',max_length=255, null=True, blank=True,)
    to = models.JSONField(verbose_name="TOs (as a Python list)", default=list, null=True, blank=True)
    cc = models.JSONField(verbose_name='CCs (as a Python list)', default=list, null=True, blank=True,)
    bcc = models.JSONField(verbose_name='BCCs (as a Python list)', default=list, null=True, blank=True,)
    template_subject = models.CharField(verbose_name='Template subject name',max_length=255, null=True, blank=True,)
    template_txt = models.CharField(verbose_name='Template txt name',max_length=255, null=True, blank=True,)
    template_html = models.CharField(verbose_name='Template html name',max_length=255, null=True, blank=True,)
    context = models.JSONField(verbose_name='Template Context (JSON)', default=dict, null=True, blank=True,)
    subject_text = models.TextField(verbose_name='Subject', null=True, blank=True,)
    txt_text = models.TextField(verbose_name='Rendered Txt Text', null=True, blank=True,)
    html_text = models.TextField(verbose_name='Rendered Html Text', null=True, blank=True,)
    attachments = models.JSONField(verbose_name='Attachments (as a Python list)', default=list, null=True, blank=True,)

    class Meta(object):
        verbose_name = 'Mail'
        verbose_name_plural = 'Mails'

    def __str__(self):
        return str(self.sent) + ' - ' + str(self.from_email) + ' - ' + str(self.subject_text)

    def save(self, *args, **kwargs):
        if not self.rendered:
            self.render(save=False)
        super().save(*args, **kwargs)

    def render(self, context=None, save=True):
        from .utils import safe_jsonify

        context = dict((self.context or {}) if context is None else context)
        context["uuid"] = str(self.uuid)
        self.from_email = self.from_email or settings.DEFAULT_FROM_EMAIL
        self.reply_to = self.reply_to or settings.DEFAULT_REPLY_TO_EMAIL
        if self.template_subject:
            self.subject_text = "".join(render_to_string(self.template_subject, context).splitlines())
        if self.template_txt:
            self.txt_text = render_to_string(self.template_txt, context)
        if self.template_html:
            self.html_text = render_to_string(self.template_html, context)
        self.context = safe_jsonify(context)
        self.rendered = True
        if save:
            self.save()

    @property
    def email_multi_alternatives(self):
        redirect_to = settings.MAIL_REDIRECT_TO
        message = EmailMultiAlternatives(
            subject=self.subject_text or "",
            body=self.txt_text or "",
            from_email=self.from_email,
            to=[redirect_to] if redirect_to else self.to,
            cc=None if redirect_to else self.cc,
            bcc=None if redirect_to else self.bcc,
            reply_to=[self.reply_to] if self.reply_to else [],
        )
        if self.html_text:
            message.attach_alternative(self.html_text, "text/html")
        for relative in self.attachments or []:
            if not settings.MAIL_ATTACHMENTS_ROOT:
                raise ValidationError("La cartella degli allegati non è configurata.")
            root = Path(settings.MAIL_ATTACHMENTS_ROOT).resolve()
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValidationError("Allegato non disponibile nella cartella configurata.")
            message.attach_file(path)
        return message

    def send(self):
        if self.pk is None:
            self.save()
        pending = type(self).objects.filter(pk=self.pk, sent=False, sending_since__isnull=True)
        claim = timezone.now()
        if not pending.update(sending_since=claim):
            return False
        claimed = type(self).objects.filter(pk=self.pk, sending_since=claim)
        self.refresh_from_db()
        try:
            if not self.rendered:
                self.render()
            accepted = self.email_multi_alternatives.send() == 1
        except Exception as exc:
            accepted = False
            error = type(exc).__name__
        else:
            error = "Backend senza conferma di invio"
        if not accepted:
            claimed.update(retry=Coalesce("retry", 0) + 1, sending_since=None)
            self.refresh_from_db()
            add_log(level=4, custom_message=f"Email {self.pk}: {error}")
            return False

        claimed.update(sent=True, end_date=timezone.now(), sending_since=None)
        self.refresh_from_db()
        add_log(level=2, custom_message=f"Email {self.pk} accettata dal backend di invio.")
        return True


class NotificationSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    email_on_comment = models.BooleanField("ricevi email alla ricezione di commenti", default=False)
    email_on_review = models.BooleanField("ricevi email alla ricezione di recensioni", default=False)

    feedback_email = models.EmailField("email per commenti e recensioni", blank=True)
    store_email = models.EmailField(
        "email per nuovi ordini e avvisi al negozio", blank=True,
        help_text="Riceve anche i messaggi dalla pagina Contatti e le richieste dei clienti sui loro ordini.",
    )

    class ErrorLevel(models.IntegerChoices):
        DISABLED = 0, "Disattivate"
        WARNING = 3, "Avvisi, errori e critici"
        ERROR = 4, "Errori e critici"
        CRITICAL = 5, "Solo critici"

    error_email = models.EmailField("email per gli errori", blank=True)
    error_level = models.PositiveSmallIntegerField(
        "livello minimo da notificare", choices=ErrorLevel.choices, default=ErrorLevel.DISABLED,
        help_text="Si applica agli errori HTTP registrati. I 4xx sono avvisi, i 5xx sono errori.",
    )

    instagram_url = models.URLField("pagina Instagram", blank=True)
    facebook_url = models.URLField("pagina Facebook", blank=True)

    class Meta:
        verbose_name = "notifiche"
        verbose_name_plural = "notifiche"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="unique_notification_settings")]

    def __str__(self):
        return "Notifiche"
