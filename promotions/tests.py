from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Coupon, Promotion, ReferralCustomer


class CouponAdminTests(TestCase):
    def test_staff_generates_multiple_codes_for_an_offline_customer(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        now = timezone.now()
        promotion = Promotion.objects.create(
            name="Passaparola", kind=Promotion.Kind.COUPON, value=10,
            starts_at=now, ends_at=now + timedelta(days=1),
        )
        customer = ReferralCustomer.objects.create(name="Cliente offline")
        url = reverse("admin:promotions_generate", args=[promotion.pk])
        self.assertContains(self.client.get(url), "Numero di coupon")
        result = self.client.post(url, {"quantity": 3, "owner": customer.pk, "max_uses": 2})
        self.assertEqual(result.status_code, 302)
        codes = Coupon.objects.filter(promotion=promotion, owner=customer, max_uses=2)
        self.assertEqual(len(set(codes.values_list("code", flat=True))), 3)
