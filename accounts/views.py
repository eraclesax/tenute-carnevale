from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from .forms import RegistrationForm


@login_required
def home(request):
    return render(request, "accounts/home.html")


def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:home")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, _("Registrazione completata."))
            return redirect("accounts:home")
        messages.error(request, _("La registrazione non è riuscita. Correggi i campi indicati."))
    return render(request, "accounts/register.html", {"form": form})


class SignInView(LoginView):
    def form_invalid(self, form):
        messages.error(self.request, _("Accesso non riuscito. Controlla i dati inseriti."))
        return super().form_invalid(form)
