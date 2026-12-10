from uuid import uuid4

from django.contrib import admin, messages
from django.contrib.auth import get_permission_codename
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, router, transaction


def copy_fields(source):
    """Restituisce i valori dei campi, mantenendo i riferimenti ai file esistenti."""
    return {
        field.attname: field.value_from_object(source)
        for field in source._meta.concrete_fields
        if not field.primary_key
    }


class CopyObjectAdminMixin:
    """Abilita la copia solo per i modelli che dichiarano esplicitamente le proprie regole."""

    actions = ("copy_selected_objects",)
    copy_name_field = ""
    copy_unique_name = False
    copy_overrides = {}
    copy_children = ()

    def copied_values(self, source):
        """Prepara nomi e identificativi della copia e azzera i campi specifici del modello."""
        data = copy_fields(source)
        token = uuid4().hex[:12]
        for field in source._meta.concrete_fields:
            original = getattr(field, "translated_field", field)
            if self.copy_name_field and original.name == self.copy_name_field and data.get(field.attname):
                suffix = f" (copia {token})" if self.copy_unique_name or field.unique or original.unique else " (copia)"
                data[field.attname] = data[field.attname][:field.max_length - len(suffix)] + suffix
        if "slug" in data:
            limit = source._meta.get_field("slug").max_length - len(token) - 7
            data["slug"] = f"{source.slug[:limit].rstrip('-')}-copia-{token}"
        data.update(self.copy_overrides)
        return data

    def copy_object(self, request, source):
        """Salva una copia atomica con le relazioni e le righe inline previste."""
        database = router.db_for_write(self.model, instance=source)
        with transaction.atomic(using=database):
            target = self.model(**self.copied_values(source))
            target.full_clean()
            target.save(using=database)
            for field in self.model._meta.many_to_many:
                getattr(target, field.name).set(getattr(source, field.name).all())
            for relation in self.copy_children:
                related = source._meta.get_field(relation)
                children = getattr(source, relation).all()
                opts = related.related_model._meta
                if children.exists() and not request.user.has_perm(f"{opts.app_label}.{get_permission_codename('add', opts)}"):
                    raise PermissionDenied
                for child in children:
                    data = copy_fields(child)
                    data[related.field.attname] = target.pk
                    related.related_model.objects.using(database).create(**data)
            self.log_addition(request, target, f"Copia di {source}.")
        return target

    @admin.action(description="Copia oggetto", permissions=["add"])
    def copy_selected_objects(self, request, queryset):
        """Duplica gli oggetti selezionati e segnala le copie che non si possono salvare."""
        copied = 0
        for source in queryset:
            if not self.has_view_or_change_permission(request, source):
                continue
            try:
                self.copy_object(request, source)
            except PermissionDenied:
                self.message_user(request, f"Permessi insufficienti per copiare le righe collegate a «{source}».", messages.ERROR)
            except (ValidationError, IntegrityError):
                self.message_user(request, f"Impossibile copiare «{source}». Verifica i dati e i vincoli del modello.", messages.ERROR)
            else:
                copied += 1
        if copied:
            self.message_user(request, f"Oggetti copiati: {copied}.", messages.SUCCESS)
