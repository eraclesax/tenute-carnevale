from django.urls import path

from . import views

app_name = "shop"

urlpatterns = [
    path("shop/", views.catalog, name="catalog"),
    path("categoria-prodotto/<slug:slug>/", views.catalog, name="category"),
    path("prodotto/<slug:slug>/", views.product, name="product"),
    path("prodotto/<slug:slug>/aggiungi/", views.add_catalog_product, name="add_catalog_product"),
    path("prodotto/<slug:slug>/like/", views.like_product, name="like_product"),
    path("prodotto/<slug:slug>/share/", views.share_product, name="share_product"),
    path("carrello/", views.cart, name="cart"),
    path("carrello/<int:pk>/", views.update_cart, name="update_cart"),
    path("pagamento/", views.checkout, name="checkout"),
    path("pagamento/spedizione/", views.checkout_shipping, name="checkout_shipping"),
    path("pagamento/metodi/", views.checkout_payment, name="checkout_payment"),
    path("pagamento/completato/", views.payment_result, name="payment_complete"),
    path("pagamento/non-completato/", views.payment_result, {"incomplete": True}, name="payment_incomplete"),
]
