from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetConfirmView
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.translation import gettext as _

from mail.notifications import store_notification_email
from mail.utils import deliver_mail
from shop.models import Order

from .address_book import locked_address_book
from .forms import BILLING_ADDRESS_FIELDS, AccountProfileForm, OrderRequestForm, RegistrationForm, SavedAddressForm, SignInForm
from .italian_addresses import italian_localities
from .models import SavedAddress
from .notifications import notify_account, notify_password_updated


@require_http_methods(["GET", "HEAD"])
def postal_code_localities(request, postal_code):
    return JsonResponse({"localities": italian_localities(postal_code)})


def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                notify_account(
                    user.email, _("Benvenuto su Tenute Carnevale"),
                    _("Il tuo account è stato creato. Da qui puoi consultare i tuoi ordini e gestire i tuoi dati."),
                    profile_link=True,
                )
            login(request, user)
            messages.success(request, _("Registrazione completata."))
            return redirect("accounts:profile")
        messages.error(request, _("La registrazione non è riuscita. Correggi i campi indicati."))
    return render(request, "accounts/register.html", {"form": form})


class SignInView(LoginView):
    authentication_form = SignInForm

    def form_invalid(self, form):
        messages.error(self.request, _("Accesso non riuscito. Controlla i dati inseriti."))
        return super().form_invalid(form)


class AccountPasswordChangeView(PasswordChangeView):
    @transaction.atomic
    def form_valid(self, form):
        """Salva la nuova password e accoda la conferma."""
        response = super().form_valid(form)
        notify_password_updated(self.request.user.email)
        return response


class AccountPasswordResetConfirmView(PasswordResetConfirmView):
    @transaction.atomic
    def form_valid(self, form):
        """Completa il reset con il token di Django e accoda la conferma."""
        response = super().form_valid(form)
        notify_password_updated(form.user.email)
        return response


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def profile(request):
    old_email = request.user.email
    form = AccountProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            if "email" in form.changed_data:
                for email in dict.fromkeys((old_email, user.email)):
                    notify_account(
                        email, _("Indirizzo email aggiornato"),
                        _("L’indirizzo email del tuo account è stato modificato. Se non hai effettuato tu la modifica, contattaci."),
                    )
            elif {"first_name", "last_name"}.intersection(form.changed_data):
                notify_account(
                    user.email, _("Dati account aggiornati"),
                    _("I dati del tuo account sono stati aggiornati. Se non hai effettuato tu la modifica, contattaci."),
                    profile_link=True,
                )
        messages.success(request, _("Informazioni account aggiornate."))
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def delete_account(request):
    if request.method == "POST":
        email = request.user.email
        with transaction.atomic():
            request.user.delete()
            notify_account(email, _("Account cancellato"), _("La cancellazione del tuo account è stata completata."))
        logout(request)
        messages.success(request, _("Account cancellato."))
        return redirect("pages:home")
    return render(request, "accounts/delete_account.html")


@login_required
@never_cache
def addresses(request):
    return render(request, "accounts/addresses.html", {"addresses": request.user.saved_addresses.all()})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def edit_address(request, pk=None):
    existing = get_object_or_404(request.user.saved_addresses, pk=pk) if pk is not None else None
    initial = {"customer_type": existing.customer_type if existing else SavedAddress.CustomerType.PRIVATE}
    if existing:
        initial["separate_billing"] = any(
            getattr(existing, field) != getattr(existing, "shipping_" + field.removeprefix("billing_"))
            for field in BILLING_ADDRESS_FIELDS
        )
    else:
        requested_type = request.GET.get("customer_type")
        if requested_type in SavedAddress.CustomerType.values:
            initial["customer_type"] = requested_type

    data = None
    if request.method == "POST":
        data = request.POST.copy()
        data.setdefault("customer_type", initial["customer_type"])
    form = SavedAddressForm(data, instance=existing, initial=initial)
    if request.method == "POST" and form.is_valid():
        address = form.save(commit=False)
        with transaction.atomic():
            book = locked_address_book(request.user)
            if existing:
                current = get_object_or_404(book, pk=pk)
                address.is_default = current.is_default
            else:
                address.user = request.user
                address.is_default = not book.exists()
            address.save()
        messages.success(request, _("Indirizzo salvato."))
        return redirect("accounts:addresses")
    return render(request, "accounts/address_form.html", {"form": form, "is_edit": existing is not None})


@login_required
@require_POST
@transaction.atomic
def address_action(request, pk=None):
    action = request.POST.get("action")
    if pk is None:
        if action != "default":
            raise Http404
        try:
            pk = int(request.POST.get("default_address", ""))
        except ValueError:
            raise Http404 from None
    book = locked_address_book(request.user)
    address = get_object_or_404(book, pk=pk)
    if action == "default":
        book.filter(is_default=True).exclude(pk=pk).update(is_default=False)
        book.filter(pk=pk).update(is_default=True)
        messages.success(request, _("Indirizzo predefinito aggiornato."))
    elif action == "remove":
        address.delete()
        if address.is_default:
            replacement = book.first()
            if replacement:
                book.filter(pk=replacement.pk).update(is_default=True)
        messages.success(request, _("Indirizzo rimosso."))
    return redirect("accounts:addresses")


@login_required
@never_cache
def orders(request):
    page = Paginator(request.user.orders.all().order_by("-created_at", "-pk"), 20).get_page(request.GET.get("page"))
    return render(request, "accounts/orders.html", {"page_obj": page})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def order_detail(request, reference):
    order = get_object_or_404(request.user.orders.prefetch_related("lines", "stripe_refunds"), reference=reference)
    form = OrderRequestForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        recipient = store_notification_email()
        if not recipient:
            form.add_error(None, _("Il modulo di contatto è temporaneamente indisponibile. Riprova più tardi."))
        else:
            deliver_mail(
                f"Richiesta per l’ordine {order.code} · Tenute Carnevale",
                f"Ordine: {order.code}\n\n{form.cleaned_data['message']}",
                [recipient], reply_to=request.user.email or order.email, reference=order.code, after_commit=True,
            )
            messages.success(request, _("Richiesta ricevuta."))
            return redirect("accounts:order_detail", reference=order.reference)

    refunded_cents = sum(refund.amount_cents for refund in order.stripe_refunds.all() if refund.status == "succeeded")
    return render(request, "accounts/order_detail.html", {
        "order": order, "refunded": Decimal(refunded_cents) / 100, "form": form,
        "carrier_cost": order.shipping_cost - (order.packing_cost or 0),
    })


@login_required
@require_POST
def resume_payment(request, reference):
    order = get_object_or_404(request.user.orders, reference=reference, status=Order.Status.RECEIVED)
    request.session["checkout_order"] = str(order.reference)
    return redirect("shop:checkout_payment")
