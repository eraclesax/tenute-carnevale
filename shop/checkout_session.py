from .models import StripeCheckoutDraft


def sync_stripe_cart(request):
    """Riconcilia il carrello della sessione con la bozza Stripe e restituisce una prenotazione aperta."""
    reference = request.session.get("stripe_checkout")
    if not reference:
        return None
    draft = StripeCheckoutDraft.objects.filter(pk=reference).first()
    if draft and draft.closed_at is None:
        return draft
    request.session.pop("stripe_checkout", None)
    if request.session.get("checkout_draft", {}).get("reference") == reference:
        request.session.pop("checkout_draft", None)
    if draft and not draft.order_id:
        request.stripe_checkout_expired = True
    if draft and draft.order_id:
        cart = request.session.get("product_cart", {}).copy()
        prices = request.session.get("cart_prices", {}).copy()
        for key, quantity in draft.cart_quantities.items():
            left = cart.get(key, 0) - quantity
            if left > 0:
                cart[key] = left
            else:
                cart.pop(key, None)
                prices.pop(key, None)
        request.session["product_cart"] = cart
        request.session["cart_prices"] = prices
        if not cart:
            request.session.pop("promotion_coupon", None)
        order = draft.order
        if order.user_id == request.user.pk or request.session.get("guest_checkout_order") == reference:
            request.session["checkout_order"] = reference
    return None


def stripe_cart_middleware(get_response):
    """Sincronizza le quantità pagate prima che una vista legga o modifichi il carrello."""
    def middleware(request):
        request.stripe_checkout = sync_stripe_cart(request)
        return get_response(request)
    return middleware
