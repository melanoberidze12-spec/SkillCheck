from django.test import TestCase
from django.urls import reverse


class AuthPagesTests(TestCase):
    def test_login_and_register_render(self):
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        self.assertEqual(self.client.get(reverse("register")).status_code, 200)

    def test_bad_login_shows_error(self):
        resp = self.client.post(reverse("login"), {"username": "nobody", "password": "x"})
        self.assertContains(resp, "Invalid username or password")
