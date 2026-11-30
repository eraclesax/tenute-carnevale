def cart_item_count(request):
    """Restituisce il totale delle unità nel carrello salvato nella sessione."""
    cart = request.session.get("product_cart", {})
    return {"cart_item_count": sum(cart.values())}
