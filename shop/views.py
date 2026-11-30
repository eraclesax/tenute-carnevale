from decimal import Decimal

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.translation import gettext as _

from .forms import CheckoutForm, QuantityForm, RecensioneForm
from .models import Category, Product


def catalog(request, slug=None):
    category = get_object_or_404(Category, slug=slug) if slug else None
    products = Product.objects.filter(active=True)
    if category:
        products = products.filter(categories=category)
    query = request.GET.get("q", "").strip()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
    return render(request, "shop/catalog.html", {
        "products": products, "categories": Category.objects.all(), "category": category, "query": query,
    })


def product(request, slug):
    item = get_object_or_404(Product, slug=slug, active=True)
    review_post = request.method == "POST" and request.POST.get("action") == "review"
    review_form = RecensioneForm(request.POST, request.FILES) if review_post else RecensioneForm()
    if review_post and review_form.is_valid():
        review = review_form.save(commit=False)
        review.prodotto = item
        review.save()
        messages.success(request, _("Recensione ricevuta e in attesa di moderazione."))
        return redirect(f"{item.get_absolute_url()}#recensioni")

    cart_post = request.method == "POST" and not review_post
    form = QuantityForm(request.POST if cart_post else None)
    if cart_post and form.is_valid():
        cart = request.session.get("product_cart", {})
        key = str(item.pk)
        quantity = cart.get(key, 0) + form.cleaned_data["quantity"]
        if quantity <= item.purchasable_quantity:
            cart[key] = quantity
            request.session["product_cart"] = cart
            prices = request.session.get("cart_prices", {})
            prices.setdefault(key, str(item.price))
            request.session["cart_prices"] = prices
            return redirect("shop:cart")
        form.add_error("quantity", _("La quantità richiesta supera quella disponibile."))
    return render(request, "shop/product.html", {
        "product": item,
        "form": form,
        "review_form": review_form,
        "reviews": item.recensioni.filter(approvata=True),
        "related": item.related_products.filter(active=True).exclude(pk=item.pk),
        "specs": item.caratteristiche.select_related("caratteristica"),
    })


def cart_context(request):
    stored = request.session.get("product_cart", {})
    prices = request.session.get("cart_prices", {})
    products = Product.objects.in_bulk(stored)
    lines = []
    for key, quantity in stored.items():
        item = products.get(int(key))
        limit = item.purchasable_quantity if item else 0
        valid = limit >= quantity
        price_changed = bool(item and prices.get(key) not in (None, str(item.price)))
        if item and price_changed:
            prices[key] = str(item.price)
        lines.append({
            "pk": key,
            "product": item if item and item.active else None,
            "quantity": quantity,
            "limit": limit,
            "valid": valid,
            "price_changed": price_changed,
            "total": item.price * quantity if valid else Decimal("0.00"),
        })
    return {
        "lines": lines,
        "blocked": any(not line["valid"] for line in lines),
        "subtotal": sum((line["total"] for line in lines), Decimal("0.00")),
        "prices": prices,
    }


@never_cache
def cart(request):
    context = cart_context(request)
    if any(line["price_changed"] for line in context["lines"]):
        request.session["cart_prices"] = context["prices"]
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
        elif not item or form.cleaned_data["quantity"] > item.purchasable_quantity:
            messages.error(request, _("La quantità richiesta supera quella disponibile."))
        else:
            stored[key] = form.cleaned_data["quantity"]
    request.session["product_cart"] = stored
    return redirect("shop:cart")


@never_cache
@require_http_methods(["GET", "POST"])
def checkout(request):
    context = cart_context(request)
    prices_changed = any(line["price_changed"] for line in context["lines"])
    if not context["lines"]:
        messages.info(request, _("Aggiungi un prodotto al carrello per procedere al checkout."))
    if context["blocked"]:
        messages.warning(request, _("La disponibilità è cambiata. Rivedi le quantità nel carrello."))
    if prices_changed:
        messages.warning(request, _("Il prezzo di uno o più prodotti è cambiato. Rivedi il carrello prima di continuare."))
    if not context["lines"] or context["blocked"] or prices_changed:
        return redirect("shop:cart")

    initial = {}
    if request.user.is_authenticated:
        initial = {"recipient": request.user.get_full_name(), "email": request.user.email}
    form = CheckoutForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and request.POST.get("action") != "edit":
        if form.is_valid():
            return render(request, "shop/checkout_review.html", {**context, "shipping": form.cleaned_data, "form": form})
        messages.error(request, _("Controlla i dati di spedizione evidenziati prima di continuare."))
    return render(request, "shop/checkout.html", {**context, "form": form})
