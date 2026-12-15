from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import AdminSignInForm
from .models import User

admin.site.login_form = AdminSignInForm


@admin.register(User)
class AccountAdmin(UserAdmin):
    def save_model(self, request, obj, form, change):
        if change and "email" in form.changed_data:
            obj.invalidate_email_verification()
        super().save_model(request, obj, form, change)
