from django.contrib import messages
from django.contrib.auth import get_permission_codename
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from product_packaging.models import Confezione
from shop.models import Product

from .forms import StockForm


STOCK_GROUPS = (
    ("product", "Prodotti", Product.objects.all()),
    ("package", "Confezioni", Confezione.objects.all()),
)


def editable_groups(user):
    """Produce prefisso, titolo e queryset per ogni gruppo di scorte modificabile dall’utente."""
    for prefix, title, queryset in STOCK_GROUPS:
        opts = queryset.model._meta
        permission = f"{opts.app_label}.{get_permission_codename('change', opts)}"
        if user.has_perm(permission):
            yield prefix, title, queryset


def can_manage_stock(user):
    """Restituisce True se l’utente può modificare almeno un gruppo di scorte."""
    return any(editable_groups(user))


class StockConflict(Exception):
    pass


@require_http_methods(["GET", "POST"])
def stock_view(request, admin_site):
    groups = [
        (prefix, title, queryset.model, list(queryset.all()))
        for prefix, title, queryset in editable_groups(request.user)
    ]
    if not groups:
        raise PermissionDenied

    form = StockForm(groups, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        original = form.cleaned_data["snapshot"]
        if original.keys() != (form.cleaned_data.keys() - {"snapshot"}):
            form.add_error(None, "L’elenco è cambiato. Ricarica la pagina e riprova.")
        else:
            changed = 0
            try:
                with transaction.atomic():
                    for _, model, rows in form.sections:
                        for item, field in rows:
                            previous = original[field.name]
                            quantity = form.cleaned_data[field.name]
                            if quantity == previous:
                                continue
                            updated = model.objects.filter(pk=item.pk, stock_quantity=previous).update(
                                stock_quantity=quantity,
                            )
                            if not updated:
                                raise StockConflict
                            changed += updated
            except StockConflict:
                form.add_error(None, "Una quantità è stata aggiornata nel frattempo. Ricarica la pagina e riprova.")
            else:
                messages.success(request, f"Quantità aggiornate: {changed}.")
                return redirect(reverse(f"{admin_site.name}:warehouse_stock"))

    request.current_app = admin_site.name
    return TemplateResponse(request, "warehouse/stock.html", {
        **admin_site.each_context(request),
        "title": "Magazzino",
        "form": form,
    })
