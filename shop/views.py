from decimal import Decimal

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import QuantityForm
from .models import Category, Product


def catalog(request, slug=None):
    category = get_object_or_404(Category, slug=slug) if slug else None
    products = Product.objects.filter(active=True)
    if category:
        products = products.filter(category=category)
    query = request.GET.get("q", "").strip()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
    return render(request, "shop/catalog.html", {
        "products": products, "categories": Category.objects.all(), "category": category, "query": query,
    })


def product(request, slug):
    item = get_object_or_404(Product, slug=slug, active=True)
    form = QuantityForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and item.available and form.is_valid():
        cart = request.session.get("product_cart", {})
        key = str(item.pk)
        quantity = cart.get(key, 0) + form.cleaned_data["quantity"]
        if quantity <= 999:
            cart[key] = quantity
            request.session["product_cart"] = cart
            return redirect("shop:cart")
        form.add_error("quantity", "Puoi aggiungere al massimo 999 unità per prodotto.")
    return render(request, "shop/product.html", {"product": item, "form": form})


def cart_context(request):
    stored = request.session.get("product_cart", {})
    products = Product.objects.filter(pk__in=stored, active=True, available=True)
    lines = []
    for product in products:
        quantity = stored[str(product.pk)]
        lines.append({"product": product, "quantity": quantity, "total": product.price * quantity})
    return {"lines": lines, "subtotal": sum((line["total"] for line in lines), Decimal("0.00"))}


def cart(request):
    return render(request, "shop/cart.html", cart_context(request))


@require_POST
def update_cart(request, pk):
    stored = request.session.get("product_cart", {})
    key = str(pk)
    if key in stored:
        if "remove" in request.POST:
            del stored[key]
        else:
            form = QuantityForm(request.POST)
            if form.is_valid():
                stored[key] = form.cleaned_data["quantity"]
            else:
                messages.error(request, "Inserisci una quantità da 1 a 999.")
        request.session["product_cart"] = stored
    return redirect("shop:cart")


def checkout(request):
    context = cart_context(request)
    if not context["lines"]:
        return redirect("shop:cart")
    # La conferma dell'ordine dipenderà dalle regole approvate di scorte,
    # spedizione e pagamento. Il riepilogo rilegge i prezzi correnti dal catalogo.
    return render(request, "shop/checkout.html", context)
