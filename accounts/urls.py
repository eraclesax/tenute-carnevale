from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy
from django.views.generic import RedirectView

from . import views

app_name = "accounts"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="accounts:profile")),
    path("profilo/", views.profile, name="profile"),
    path("profilo/email/invia/", views.resend_email_verification, name="resend_email_verification"),
    path("profilo/email/verifica/<str:token>/", views.verify_email, name="verify_email"),
    path("profilo/cancella/", views.delete_account, name="delete_account"),
    path("indirizzi/predefinito/", views.address_action, name="address_default"),
    path("indirizzi/", views.addresses, name="addresses"),
    path("indirizzi/cap/<str:postal_code>/", views.postal_code_localities, name="postal_code_localities"),
    path("indirizzi/nuovo/", views.edit_address, name="address_add"),
    path("indirizzi/<int:pk>/", views.edit_address, name="address_edit"),
    path("indirizzi/<int:pk>/azione/", views.address_action, name="address_action"),
    path("ordini/", views.orders, name="orders"),
    path("ordini/<uuid:reference>/", views.order_detail, name="order_detail"),
    path("ordini/<uuid:reference>/paga/", views.resume_payment, name="resume_payment"),
    path("registrazione/", views.register, name="register"),
    path("login/", views.SignInView.as_view(), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("password/", views.AccountPasswordChangeView.as_view(success_url=reverse_lazy("accounts:password_change_done")), name="password_change"),
    path("password/fatto/", auth.PasswordChangeDoneView.as_view(), name="password_change_done"),
    path(
        "lost-password/",
        auth.PasswordResetView.as_view(
            html_email_template_name="registration/password_reset_email_body.html",
            subject_template_name="registration/password_reset_subject.txt",
            success_url=reverse_lazy("accounts:password_reset_done"),
        ),
        name="password_reset",
    ),
    path("lost-password/inviata/", auth.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", views.AccountPasswordResetConfirmView.as_view(success_url=reverse_lazy("accounts:password_reset_complete")), name="password_reset_confirm"),
    path("reset/completato/", auth.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
]
