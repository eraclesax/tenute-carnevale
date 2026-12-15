from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import AdminSignInForm
from .models import User

admin.site.login_form = AdminSignInForm
admin.site.register(User, UserAdmin)
