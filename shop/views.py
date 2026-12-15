from decimal import Decimal
from uuid import uuid4

import stripe

from django.conf import settings
from django.contrib import messages
from django.contrib.sessions.models import Session
from django.db import transaction
from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.crypto import salted_hmac
from django.utils.formats import number_format
from django.utils import timezone
from django.utils.translation import get_language, gettext as _

from django_countries.fields import Country

from accounts.address_book import address_values, save_order_address
from accounts.forms import BILLING_ADDRESS_FIELDS
from accounts.order_linking import link_guest_order
from config.reactions import reaction_visitor
from logger.utils import log_view_exception
from mail.notifications import notify_feedback
from product_packaging.packing import cheapest_packing, packing_cost

from promotions.models import CouponUse
from promotions.services import add_cart_promotion_details, choose_promotions, decorate_products

from .checkout_session import sync_stripe_cart
from .ecoparcel_drafts import discard_alternative_drafts
from .forms import CheckoutForm, QuantityForm, RecensioneForm, ShippingMethodForm
from .models import (
    EcoparcelDraft,
    CASH_ON_DELIVERY_METHODS, PAYMENT_LABELS, Category, FasciaPrezzo, Order, OrderLine, OrderSettings,
    PrezzoProdotto, Product, ProductLike, ProductShare, StripeCheckoutDraft,
)
from .notifications import notify_customer, notify_store
from .order_workflow import OrderStockChanged, deduct_order_packages, deduct_order_stock
from .shipping import checkout_shipping_quotes, destination_zone_ids, eligible_ecoparcel_services
from .shipping_vat import merchandise_weights, packing_weights, shipping_vat_quote, vat_multiplier
from .stripe_checkout import (
    cancel_draft_checkout, reconcile_checkout_return, reconcile_draft_return, start_checkout,
    start_draft_checkout, stripe_configured,
)
from .stripe_drafts import reserve_stripe_checkout


def priced_products(request, products):
    """Aggiunge il prezzo della fascia di destinazione, usando il prezzo base in assenza di una tariffa."""
    draft = request.session.get("checkout_draft", {})
    country = draft.get("details", {}).get("shipping_country") if draft.get("owner") == checkout_owner(request) else None
    fascia = FasciaPrezzo.per_paese(country or getattr(request, "client_country_code", None))
    if fascia is None:
        return products.annotate(unit_price=F("price"))
    tier_price = PrezzoProdotto.objects.filter(prodotto_id=OuterRef("pk"), fascia=fascia).values("importo")
    return products.annotate(unit_price=Coalesce(Subquery(tier_price[:1]), F("price")))


def catalog(request, slug=None):
    category_slug = slug or request.GET.get("category")
    category = get_object_or_404(Category, slug=category_slug) if category_slug else None
    products = Product.objects.filter(active=True)
    if category:
        products = products.filter(categories=category)
    availability = request.GET.get("availability")
    can_buy = Q(available=True, stock_quantity__gt=0)
    if availability == "available":
        products = products.filter(can_buy)
    elif availability == "unavailable":
        products = products.exclude(can_buy)
    query = request.GET.get("q", "").strip()
    if query:
        # La query resta la stessa quando il visitatore cambia lingua.
        matches = Q()
        for code, _label in settings.LANGUAGES:
            matches |= Q(**{f"name_{code}__icontains": query}) | Q(**{f"description_{code}__icontains": query})
        products = products.filter(matches)
    products = products.order_by(F("shop_position").asc(nulls_last=True), "name", "pk")
    return render(request, "shop/catalog.html", {
        "products": decorate_products(priced_products(request, products)), "categories": Category.objects.all(), "category": category,
        "query": query, "availability": availability,
    })


def product(request, slug):
    item = get_object_or_404(priced_products(request, Product.objects.all()), slug=slug, active=True)
    review_post = request.method == "POST" and request.POST.get("action") == "review"
    review_form = RecensioneForm(request.POST, request.FILES) if review_post else RecensioneForm()
    if review_post and review_form.is_valid():
        review = review_form.save(commit=False)
        review.prodotto = item
        with transaction.atomic():
            review.save()
            notify_feedback(
                "email_on_review", "Nuova recensione · Tenute Carnevale",
                f"Hai ricevuto una recensione per il prodotto «{item.name}».",
            )
        messages.success(request, _("Recensione ricevuta e in attesa di moderazione."))
        return redirect(f"{item.get_absolute_url()}#recensioni")

    cart_post = request.method == "POST" and not review_post
    form = QuantityForm(request.POST if cart_post else None)
    if cart_post and form.is_valid():
        if add_to_cart(request, item, form.cleaned_data["quantity"]) is not None:
            return redirect("shop:cart")
        form.add_error("quantity", _("La quantità richiesta supera quella disponibile."))
    form.fields["quantity"].widget.attrs["max"] = item.purchasable_quantity
    decorate_products([item])
    return render(request, "shop/product.html", {
        "product": item,
        "form": form,
        "review_form": review_form,
        "review_open": review_post,
        "gallery_images": list(item.immagini.all()),
        "liked": product_likes(request, item).exists(),
        "reviews": item.recensioni.filter(approvata=True),
        "related": decorate_products(priced_products(request, item.related_products.filter(active=True).exclude(pk=item.pk))),
        "specs": item.caratteristiche.select_related("caratteristica"),
    })


def product_likes(request, item):
    """Restituisce i Mi piace già registrati per il prodotto e il visitatore o account."""
    identity = Q(visitor=reaction_visitor(request))
    if request.user.is_authenticated:
        identity |= Q(user=request.user)
    return ProductLike.objects.filter(identity, product=item)


@require_POST
@transaction.atomic
def like_product(request, slug):
    """Registra un Mi piace sul prodotto visibile e torna alla scheda."""
    item = get_object_or_404(Product, slug=slug, active=True)
    if not product_likes(request, item).exists():
        identity = {"user": request.user} if request.user.is_authenticated else {"visitor": reaction_visitor(request)}
        _, created = ProductLike.objects.get_or_create(product=item, **identity)
        if created:
            Product.objects.filter(pk=item.pk).update(likes=F("likes") + 1)
    if request.headers.get("Accept") == "application/json":
        item.refresh_from_db(fields=["likes"])
        return JsonResponse({"likes": item.likes})
    return redirect(f"{item.get_absolute_url()}#reazioni")


@require_POST
@transaction.atomic
def share_product(request, slug):
    """Conta una condivisione per prodotto e sessione e restituisce il totale in JSON."""
    item = get_object_or_404(Product, slug=slug, active=True)
    _, created = ProductShare.objects.get_or_create(product=item, visitor=reaction_visitor(request))
    if created:
        Product.objects.filter(pk=item.pk).update(shares=F("shares") + 1)
        item.refresh_from_db(fields=["shares"])
    return JsonResponse({"shares": item.shares})


def cart_quantity_limit(request, item):
    """Include le unità del cliente già riservate, oltre alle scorte ancora disponibili."""
    pending = request.stripe_checkout
    reserved = pending.cart_quantities.get(str(item.pk), 0) if pending and item.active and item.available else 0
    return item.purchasable_quantity + reserved


def add_to_cart(request, item, amount):
    """Aggiunge le unità alla sessione e restituisce il totale del carrello, o None se non disponibili."""
    session = request.session
    cart = session.get("product_cart", {})
    key = str(item.pk)
    quantity = cart.get(key, 0) + amount
    if quantity > cart_quantity_limit(request, item):
        return None

    cart[key] = quantity
    session["product_cart"] = cart
    prices = session.get("cart_prices", {})
    prices.setdefault(key, str(item.unit_price.quantize(Decimal("0.01"))))
    session["cart_prices"] = prices
    return sum(cart.values())


@require_POST
def add_catalog_product(request, slug):
    item = get_object_or_404(priced_products(request, Product.objects.all()), slug=slug, active=True)
    form = QuantityForm({"quantity": request.POST.get("quantity", 1)})
    if not form.is_valid():
        message = form.errors["quantity"][0]
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"message": message}, status=400)
        messages.error(request, message)
        return redirect(item.get_absolute_url())
    total = add_to_cart(request, item, form.cleaned_data["quantity"])
    if total is None:
        message = _("La quantità richiesta supera quella disponibile.")
    else:
        message = _("Aggiunto al carrello.")

    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"cart_count": total, "message": message}, status=409 if total is None else 200)
    if total is None:
        messages.error(request, message)
        return redirect("shop:catalog")
    messages.success(request, message)
    return redirect("shop:cart")


def cart_context(request):
    """Ricostruisce dalla sessione righe, prezzi e confezioni del carrello e restituisce il contesto aggiornato."""
    stored = request.session.get("product_cart", {})
    prices = request.session.get("cart_prices", {}).copy()
    products = priced_products(request, Product.objects.all()).in_bulk(stored)
    lines = []
    for key, quantity in stored.items():
        item = products.get(int(key))
        limit = cart_quantity_limit(request, item) if item else 0
        valid = limit >= quantity
        unit_price = item.unit_price.quantize(Decimal("0.01")) if item else None
        previous_price = prices.get(key)
        price_changed = bool(item and previous_price is not None and Decimal(previous_price) != unit_price)
        if item:
            prices[key] = str(unit_price)
        lines.append({
            "pk": key,
            "product": item if item and item.active else None,
            "quantity": quantity,
            "limit": limit,
            "valid": valid,
            "price_changed": price_changed,
            "unit_price": unit_price,
            "total": unit_price * quantity if valid else Decimal("0.00"),
        })
    # Una riga non più acquistabile va corretta prima di calcolare le confezioni.
    blocked = any(not line["valid"] for line in lines)
    packing = cheapest_packing(lines) if lines and not blocked else None
    packaging_weights = packing_weights(packing or ())
    pack_total, pack_vat = shipping_vat_quote(
        packing_cost(packing or ()), packaging_weights, round_to_unit=OrderSettings.current().round_checkout_costs,
    )
    subtotal = sum((line["total"] for line in lines), Decimal("0.00"))
    coupon_code = request.session.get("promotion_coupon", "")
    offers = choose_promotions(lines, request.user, coupon_code)
    discount_amount = sum((offer.amount for offer in offers), Decimal("0.00"))
    return {
        "lines": lines,
        "applied_promotions": offers,
        "discount_amount": discount_amount,
        "coupon_eligible": any(offer.coupon for offer in offers),
        "coupon_code": coupon_code,
        "blocked": blocked,
        "packing": packing,
        "packing_unavailable": bool(lines and not blocked and packing is None),
        "packing_cost": pack_total,
        "packing_vat_breakdown": pack_vat,
        "packing_net_by_rate": packaging_weights,
        "contact_email": settings.CONTACT_EMAIL,
        "subtotal": subtotal,
        "discounted_subtotal": subtotal - discount_amount,
        "prices": prices,
    }


@never_cache
def cart(request):
    context = cart_context(request)
    if request.session.get("cart_prices", {}) != context["prices"]:
        request.session["cart_prices"] = context["prices"]
    add_cart_promotion_details(context["lines"], context["applied_promotions"])
    return render(request, "shop/cart.html", context)


@require_POST
def update_cart(request, pk):
    stored = request.session.get("product_cart", {})
    key = str(pk)
    if key not in stored:
        return redirect("shop:cart")

    if "remove" in request.POST:
        del stored[key]
        prices = request.session.get("cart_prices", {})
        prices.pop(key, None)
        request.session["cart_prices"] = prices
    else:
        form = QuantityForm(request.POST)
        item = Product.objects.filter(pk=pk).first()
        if not form.is_valid():
            messages.error(request, _("Inserisci una quantità da 1 a 999."))
        elif not item or form.cleaned_data["quantity"] > cart_quantity_limit(request, item):
            messages.error(request, _("La quantità richiesta supera quella disponibile."))
        else:
            stored[key] = form.cleaned_data["quantity"]
    request.session["product_cart"] = stored
    return redirect("shop:cart")


def checkout_cart(request):
    """Verifica il carrello della richiesta e restituisce il contesto se il checkout può proseguire, altrimenti None."""
    context = cart_context(request)
    prices_changed = any(line["price_changed"] for line in context["lines"])
    if not context["lines"]:
        messages.info(request, _("Aggiungi un prodotto al carrello per procedere al checkout."))
    if context["blocked"]:
        messages.warning(request, _("La disponibilità è cambiata. Rivedi le quantità nel carrello."))
    if prices_changed:
        messages.warning(request, _("Il prezzo di uno o più prodotti è cambiato. Rivedi il carrello prima di continuare."))
    if not context["lines"] or context["blocked"] or context["packing_unavailable"] or prices_changed:
        return None
    return context


def checkout_owner(request):
    """Restituisce l’ID dell’utente autenticato come stringa, oppure None per un ospite."""
    return str(request.user.pk) if request.user.is_authenticated else None


@never_cache
@require_http_methods(["GET", "POST"])
def checkout(request):
    if request.stripe_checkout:
        return redirect("shop:checkout_payment")
    context = checkout_cart(request)
    if context is None:
        return redirect("shop:cart")

    draft = request.session.get("checkout_draft", {})
    if draft.get("owner") != checkout_owner(request):
        draft = {}
    saved = draft.get("details", {})
    initial = dict(saved)
    initial.setdefault("customer_type", request.GET.get("customer_type") or Order.CustomerType.PRIVATE)
    initial["save_address"] = draft.get("save_address", False)
    addresses = list(request.user.saved_addresses.all()) if request.user.is_authenticated else []
    selected_id = request.GET.get("saved_address") or draft.get("saved_address")
    if request.method == "POST":
        selected_id = request.POST.get("saved_address")
    selected = next((address for address in addresses if str(address.pk) == selected_id), None)
    if not saved and not selected_id and not request.GET.get("customer_type") and request.method == "GET":
        selected = next((address for address in addresses if address.is_default), None)

    saved_addresses = {}
    for address in addresses:
        values = {**address_values(address), "customer_type": address.customer_type}
        values["separate_billing"] = any(
            values[field] != values["shipping_" + field.removeprefix("billing_")]
            for field in BILLING_ADDRESS_FIELDS
        )
        saved_addresses[str(address.pk)] = values

    if request.user.is_authenticated and not saved:
        initial.update(email=request.user.email, shipping_first_name=request.user.first_name,
                       shipping_last_name=request.user.last_name)
    if selected and (request.GET.get("saved_address") or not saved):
        initial.update(saved_addresses[str(selected.pk)])
    elif saved:
        initial["separate_billing"] = draft.get("separate_billing", any(
            saved.get(field, "") != saved.get("shipping_" + field.removeprefix("billing_"), "")
            for field in BILLING_ADDRESS_FIELDS
        ))

    data = None
    if request.method == "POST":
        data = request.POST.copy()
        if "customer_type" not in data:
            data["customer_type"] = initial["customer_type"]
    form = CheckoutForm(data, initial=initial, user=request.user)
    page_context = {
        **context, "saved_addresses": addresses, "selected_address": selected,
        "saved_address_values": saved_addresses,
    }
    if request.method == "POST":
        if form.is_valid():
            save_address = form.cleaned_data.get("save_address", False)
            details = {
                key: str(value) for key, value in form.cleaned_data.items()
                if key not in {"save_address", "separate_billing"}
            }
            request.session["checkout_draft"] = {
                "owner": checkout_owner(request), "details": details, "reference": str(uuid4()),
                "save_address": save_address,
                "separate_billing": form.cleaned_data["separate_billing"],
                "saved_address": str(selected.pk) if selected else "",
            }
            return redirect("shop:checkout_shipping")
        messages.error(request, _("Controlla i dati di spedizione evidenziati prima di continuare."))
    return render(request, "shop/checkout.html", {**page_context, "form": form})

@never_cache
@require_http_methods(["GET", "POST"])
def checkout_shipping(request):
    if request.stripe_checkout:
        return redirect("shop:checkout_payment")
    draft = request.session.get("checkout_draft")
    if not draft or draft["owner"] != checkout_owner(request):
        if not draft and request.method == "POST" and request.session.get("checkout_order"):
            return redirect("shop:checkout_payment")
        return redirect("shop:checkout")
    if not draft["details"].get("email") or not draft["details"].get("phone"):
        return redirect("shop:checkout")
    context = checkout_cart(request)
    if context is None:
        return redirect("shop:cart")

    if request.method == "POST" and "coupon_action" in request.POST:
        code = request.POST.get("coupon_code", "").strip().upper()
        if request.POST["coupon_action"] == "remove":
            request.session.pop("promotion_coupon", None)
        elif code and len(code) <= 40:
            offers = choose_promotions(context["lines"], request.user, code)
            if not any(offer.coupon for offer in offers):
                messages.error(request, _("Il coupon non è valido per questo carrello."))
            else:
                request.session["promotion_coupon"] = code
        else:
            messages.error(request, _("Inserisci un codice coupon valido."))
        return redirect("shop:checkout_shipping")

    offers = context["applied_promotions"]
    promotion_signature = tuple(offer.signature for offer in offers)
    discount_lines = {}
    for offer in offers:
        for product_id, amount in offer.lines.items():
            discount_lines[product_id] = discount_lines.get(product_id, 0) + amount
    country = draft["details"]["shipping_country"]
    lines = context["lines"]
    cart_snapshot = "|".join(
        f"{line['pk']}:{line['quantity']}:{line['unit_price']}:{line['product'].vat_rate}" for line in lines
    )
    packing = context["packing"]
    packing_snapshot = "|".join(
        f"{group.package.pk}:{group.quantity}:{group.cost}:{group.package.vat_rate}:{group.package.peso}:"
        f"{group.package.altezza}:{group.package.larghezza}:{group.package.lunghezza}:{sorted(group.contents.items())}"
        for group in packing
    )
    config = OrderSettings.current()
    base_total = context["subtotal"] - context["discount_amount"] + context["packing_cost"]
    quotes = {}
    quote_details = {}
    vat_breakdowns = {}
    payments = {}
    zone_ids = destination_zone_ids(country, draft["details"]["shipping_postal_code"])
    services = list(eligible_ecoparcel_services(zone_ids, lines)) if packing else []
    defer_quotes = request.method == "GET" and request.GET.get("preventivi") != "1" and bool(services)
    rates, ecoparcel_missing_fields = checkout_shipping_quotes(
        country, lines, packing, draft, zone_ids=zone_ids, services=() if defer_quotes else services,
        submitted_method=request.POST.get("method", ""),
        submitted_point=request.POST.get("locker_point", ""),
    )
    shipping_labels = {}
    weights = merchandise_weights(lines, context["packing_net_by_rate"], discounts=discount_lines)
    for rate in rates:
        service = rate.service
        supplier_rate = service.ecoparcel_supplier_vat_rate if service.ecoparcel_live_rates else 0
        carrier_net = rate.amount / vat_multiplier(supplier_rate)
        carrier_cost, shipping_vat = shipping_vat_quote(carrier_net, weights, round_to_unit=config.round_checkout_costs)
        previous_total = base_total + carrier_cost
        available = online_payment_methods(config, previous_total)
        if not service.ecoparcel_live_rates:
            for method, enabled in zip(CASH_ON_DELIVERY_METHODS, (
                service.permette_contrassegno, service.contrassegno_carta, service.contrassegno_assegno,
            )):
                if enabled:
                    available.append(method)
        signature = salted_hmac(
            "checkout-quote",
            f"{draft['reference']}|{cart_snapshot}|{packing_snapshot}|{rate.source_key}|{rate.amount}|{supplier_rate}|"
            f"{carrier_cost}|{context['packing_cost']}|{available}|{promotion_signature}",
        ).hexdigest()
        key = f"{rate.source_key}:{carrier_cost:.2f}:{signature}"
        quotes[key] = rate
        payments.update((method, PAYMENT_LABELS[method]) for method in available)
        label = str(service)
        if rate.mode:
            destination = _("Consegna a un locker") if rate.points else _("Consegna a domicilio")
            label = f"{label} · {destination}"
        shipping_labels[key] = label
        quote_details[key] = {
            "carrier_cost": carrier_cost, "base_total": previous_total, "payments": available,
            "points": rate.points, "delivery_point_id": rate.delivery_point_id,
        }
        vat_breakdowns[key] = shipping_vat

    initial_method = next(iter(quotes)) if len(quotes) == 1 else ""
    if request.method == "POST":
        source = request.POST.get("method", "").rsplit(":", 2)[0]
        initial_method = next((key for key, rate in quotes.items() if rate.source_key == source), initial_method)
    initial_payments = quote_details[initial_method]["payments"] if initial_method else []
    form = ShippingMethodForm(
        request.POST if request.method == "POST" else None,
        choices=[
            (key, f"{shipping_labels[key]} — {number_format(quote_details[key]['carrier_cost'], decimal_pos=2)} €")
            for key, rate in quotes.items()
        ],
        payment_choices=list(payments.items()),
        initial={
            "method": initial_method,
            "payment": initial_payments[0] if len(initial_payments) == 1 else "",
        },
    )
    if request.method == "POST":
        valid = form.is_valid()
        if valid:
            rate = quotes[form.cleaned_data["method"]]
            payment = form.cleaned_data["payment"]
            quote = quote_details[form.cleaned_data["method"]]
            if rate.points and not rate.delivery_point_id:
                form.add_error("method", _("Seleziona un locker disponibile."))
                valid = False
            if payment and payment not in quote["payments"]:
                form.add_error("payment", _("Seleziona un metodo di pagamento disponibile."))
                valid = False
            elif not payment and quote["payments"]:
                form.add_error("payment", form.fields["payment"].error_messages["required"])
                valid = False
        if valid:
            order_values = {
                **draft["details"],
                "user": request.user if request.user.is_authenticated else None,
                "guest_claimable": not request.user.is_authenticated,
                "language": get_language(),
                "accepted_at": timezone.now() if config.auto_accept_orders else None,
                "shipping_method": shipping_labels[form.cleaned_data["method"]],
                "shipping_notes": form.cleaned_data["shipping_notes"],
                "stock_reserved": True,
                "shipping_cost": quote["carrier_cost"] + context["packing_cost"],
                "packing_cost": context["packing_cost"],
                "packing_vat_breakdown": context["packing_vat_breakdown"],
                "shipping_vat_breakdown": vat_breakdowns[form.cleaned_data["method"]],
                "payment_method": payment if payment in CASH_ON_DELIVERY_METHODS else "",
                "quoted_payment_method": payment,
                "subtotal": context["subtotal"],
                "promotion_name": offers[0].promotion.name if offers else "",
                "promotion_breakdown": [
                    {"name": offer.promotion.name, "amount": str(offer.amount)} for offer in offers
                ],
                "discount_amount": context["discount_amount"],
            }
            line_values = [
                {
                    "product_id": line["product"].pk, "product_name": line["product"].name,
                    "product_sku": line["product"].sku or "", "quantity": line["quantity"],
                    "unit_price": line["unit_price"], "vat_rate": line["product"].vat_rate,
                    "discount_amount": discount_lines.get(int(line["pk"]), 0),
                }
                for line in lines
            ]
            try:
                with transaction.atomic():
                    # Serializza due conferme concorrenti dallo stesso browser.
                    Session.objects.select_for_update().filter(session_key=request.session.session_key).first()
                    pending = StripeCheckoutDraft.objects.filter(pk=draft["reference"]).first()
                    if pending or payment == "stripe":
                        existing_order = Order.objects.filter(reference=draft["reference"]).first()
                        if existing_order and not pending:
                            return redirect("shop:checkout_payment")
                        if pending is None:
                            pending = reserve_stripe_checkout(
                                draft["reference"], order_values, line_values, packing, lines, user=request.user,
                                rate=rate, offers=offers, coupon_code=context["coupon_code"],
                                save_address=draft.get("save_address"),
                            )
                    else:
                        order, created = Order.objects.get_or_create(reference=draft["reference"], defaults=order_values)
                        if created:
                            current = choose_promotions(lines, request.user, context["coupon_code"], lock_coupon=True)
                            if tuple(offer.signature for offer in current) != promotion_signature:
                                raise OrderStockChanged
                            for offer in current:
                                if offer.coupon:
                                    CouponUse.objects.create(order=order, coupon=offer.coupon)
                            if rate.draft_id and not EcoparcelDraft.objects.filter(
                                pk=rate.draft_id, retained=False, amount=rate.amount, fingerprint=rate.draft_fingerprint,
                            ).filter(
                                Q(delivery_point__id=rate.delivery_point_id) if rate.points else Q(),
                            ).update(order=order, retained=True):
                                raise OrderStockChanged
                            deduct_order_stock(lines)
                            deduct_order_packages(order, packing, lines)
                            OrderLine.objects.bulk_create(OrderLine(order=order, **values) for values in line_values)
                            if draft.get("save_address") and request.user.is_authenticated:
                                save_order_address(request.user, order)
                            link_guest_order(order)
                            notify_customer(order)
                            notify_store(order)
                            transaction.on_commit(lambda: discard_alternative_drafts(order.reference), robust=True)
            except OrderStockChanged:
                messages.warning(request, _("Prezzo o disponibilità aggiornati. Rivedi il carrello prima di continuare."))
                return redirect("shop:cart")
            if request.user.is_authenticated:
                request.session.pop("guest_checkout_order", None)
            else:
                request.session["guest_checkout_order"] = draft["reference"]
            if pending:
                request.session.pop("checkout_order", None)
                request.session["stripe_checkout"] = str(pending.reference)
                return process_draft_payment(request, pending)
            request.session["checkout_order"] = str(order.reference)
            request.session.pop("checkout_draft", None)
            request.session.pop("product_cart", None)
            request.session.pop("cart_prices", None)
            request.session.pop("promotion_coupon", None)
            if order.is_cash_on_delivery and order.accepted_at:
                return redirect("shop:payment_complete")
            if created and payment == "bank_transfer":
                return process_payment(request, order, payment)
            return redirect("shop:checkout_payment")
        if "method" in form.errors:
            messages.warning(request, _("Seleziona una tariffa di spedizione disponibile e conferma il costo aggiornato."))
    selected_quote = quote_details.get(form["method"].value())
    return render(request, "shop/checkout_shipping.html", {
        **context, "form": form, "quotes": quotes, "shipping": draft["details"],
        "shipping_country": Country(code=country),
        "billing_country": Country(code=draft["details"]["billing_country"]),
        "has_payment_methods": bool(payments),
        "quote_details": quote_details,
        "ecoparcel_missing_fields": ecoparcel_missing_fields,
        "defer_quotes": defer_quotes,
        "initial_method": initial_method,
        "initial_total": selected_quote["base_total"] if selected_quote else None,
    })


def online_payment_methods(config, total):
    """Restituisce i codici dei metodi di pagamento online disponibili per il totale indicato."""
    methods = []
    if config.bank_transfer_enabled and config.bank_transfer_iban and config.bank_transfer_beneficiary:
        methods.append("bank_transfer")
    if config.stripe_enabled and stripe_configured() and total >= Decimal("0.50"):
        methods.append("stripe")
    return methods


def order_payment_options(order, config):
    """Restituisce i codici dei metodi che possono essere avviati per l’ordine."""
    if order.status != Order.Status.RECEIVED or order.payment_confirmed_at:
        return set()
    methods = set(online_payment_methods(config, order.total))
    if not order.accepted_at or not order.stock_reserved or order.currency != "EUR":
        methods.discard("stripe")
    selected = order.payment_method or order.quoted_payment_method
    if selected:
        methods.intersection_update({selected})
    return methods


def process_payment(request, order, method):
    """Seleziona il bonifico o avvia Stripe per l’ordine e reindirizza alla pagina successiva."""
    available = order_payment_options(order, OrderSettings.current())
    if method == "stripe" and method in available:
        try:
            stripe_url = start_checkout(order)
        except stripe.StripeError as exc:
            log_view_exception(request, exc)
            messages.error(request, _("Stripe non è disponibile al momento. Riprova tra poco."))
        else:
            if stripe_url:
                return redirect(stripe_url)
            messages.info(request, _("La sessione Stripe non è più aperta. Verifica lo stato dell’ordine."))
    elif method == "bank_transfer" and method in available:
        pending = Order.objects.filter(pk=order.pk, status=Order.Status.RECEIVED, payment_confirmed_at__isnull=True)
        updated = pending.filter(payment_method="", quoted_payment_method__in=("", "bank_transfer")).update(
            payment_method="bank_transfer",
        )
        if updated or pending.filter(payment_method="bank_transfer").exists():
            return redirect("shop:payment_complete")
        messages.error(request, _("Seleziona un metodo di pagamento disponibile."))
    else:
        messages.error(request, _("Seleziona un metodo di pagamento disponibile."))
    return redirect("shop:checkout_payment")


def process_draft_payment(request, draft):
    """Invia il cliente a Stripe o mostra l’esito della prenotazione in corso."""
    if draft.user_id != request.user.pk:
        return redirect("shop:cart")
    try:
        stripe_url = start_draft_checkout(draft)
    except stripe.StripeError as exc:
        log_view_exception(request, exc)
        messages.error(request, _("Stripe non è disponibile al momento. Riprova tra poco."))
        return redirect("shop:payment_incomplete")
    return redirect(stripe_url) if stripe_url else redirect("shop:payment_complete")


def current_checkout_order(request):
    """Restituisce l’ordine della sessione o None se manca il riferimento."""
    reference = request.session.get("checkout_order")
    if not reference:
        return None
    orders = Order.objects.all()
    if request.session.get("guest_checkout_order") != reference:
        orders = orders.filter(user_id=request.user.pk if request.user.is_authenticated else None)
    return get_object_or_404(orders, reference=reference)


@never_cache
@require_http_methods(["GET", "HEAD"])
def payment_result(request, incomplete=False):
    pending = request.stripe_checkout
    if pending:
        if pending.user_id != request.user.pk:
            return redirect("shop:cart")
        reconcile_draft_return(pending)
        pending = sync_stripe_cart(request)
        if pending:
            return render(request, "shop/payment_result.html", {
                "pending_checkout": True, "incomplete": incomplete, "retry": incomplete,
            })
    if getattr(request, "stripe_checkout_expired", False):
        return render(request, "shop/payment_result.html", {
            "pending_checkout": True, "incomplete": True, "closed": True,
        })
    order = current_checkout_order(request)
    if order is None:
        return redirect("shop:checkout")
    if (
        order.status == Order.Status.RECEIVED and order.payment_method == "stripe"
        and not order.payment_confirmed_at and not incomplete
    ):
        reconcile_checkout_return(order)
        order.refresh_from_db()

    paid = order.payment_confirmed_at is not None
    closed = order.status in {Order.Status.CANCELLED, Order.Status.DELETED}
    config = OrderSettings.current()
    available = order_payment_options(order, config)
    bank_transfer = not paid and order.payment_method == "bank_transfer" and "bank_transfer" in available
    cash_on_delivery = order.is_cash_on_delivery and order.accepted_at and not paid and not closed
    if (paid or bank_transfer or cash_on_delivery) and incomplete:
        return redirect("shop:payment_complete")
    if closed and not paid and not incomplete:
        return redirect("shop:payment_incomplete")

    show_summary = bool(paid or bank_transfer or cash_on_delivery)
    order_lines = order.lines.select_related("product").prefetch_related("product__immagini") if show_summary else ()
    return render(request, "shop/payment_result.html", {
        "order": order,
        "show_summary": show_summary,
        "order_lines": order_lines,
        "carrier_cost": order.shipping_cost - (order.packing_cost or Decimal("0.00")),
        "paid": paid,
        "incomplete": incomplete,
        "closed": closed,
        "bank_transfer": bank_transfer,
        "cash_on_delivery": cash_on_delivery,
        "iban": config.bank_transfer_iban if bank_transfer else "",
        "beneficiary": config.bank_transfer_beneficiary if bank_transfer else "",
        "retry": incomplete and "stripe" in available,
    })


@never_cache
@require_http_methods(["GET", "POST"])
def checkout_payment(request):
    if request.stripe_checkout:
        if request.method == "POST" and request.stripe_checkout.user_id == request.user.pk:
            if request.POST.get("method") == "stripe":
                return process_draft_payment(request, request.stripe_checkout)
            if request.POST.get("method") == "cancel":
                try:
                    cancel_draft_checkout(request.stripe_checkout)
                except stripe.StripeError as exc:
                    log_view_exception(request, exc)
                    messages.error(request, _("Stripe non è disponibile al momento. Riprova tra poco."))
                if not sync_stripe_cart(request):
                    return redirect("shop:payment_complete" if request.session.get("checkout_order") else "shop:cart")
        return redirect("shop:payment_incomplete")
    order = current_checkout_order(request)
    if order is None:
        return redirect("shop:checkout")
    if order.payment_confirmed_at:
        return redirect("shop:payment_complete")
    if order.status in {Order.Status.CANCELLED, Order.Status.DELETED}:
        return redirect("shop:payment_incomplete")
    if order.is_cash_on_delivery and order.accepted_at:
        return redirect("shop:payment_complete")
    config = OrderSettings.current()
    available = order_payment_options(order, config)
    if request.method == "POST":
        return process_payment(request, order, request.POST.get("method"))

    bank_transfer_available = "bank_transfer" in available
    if bank_transfer_available and order.payment_method == "bank_transfer":
        return redirect("shop:payment_complete")
    packing_cost = order.packing_cost
    if packing_cost is None:
        packing_cost = order.packages.aggregate(total=Sum("cost", default=Decimal("0")))["total"]
    return render(request, "shop/checkout_payment.html", {
        "order": order,
        "payment_choices": [(method, label) for method, label in PAYMENT_LABELS.items() if method in available],
        "awaiting_review": not order.accepted_at and not bank_transfer_available,
        "packing_cost": packing_cost,
        "carrier_cost": order.shipping_cost - packing_cost,
    })
