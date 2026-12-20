from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class AuthTests(TestCase):
    def test_login_and_register_render(self):
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        self.assertEqual(self.client.get(reverse("register")).status_code, 200)

    def test_bad_login_shows_error(self):
        resp = self.client.post(reverse("login"), {"username": "nobody", "password": "x"})
        self.assertContains(resp, "Invalid username or password")

    def test_register_logs_in_and_goes_home(self):
        resp = self.client.post(reverse("register"), {
            "username": "newbie", "first_name": "Nia", "last_name": "B", "email": "n@example.com",
            "password1": "Str0ng-pass-123", "password2": "Str0ng-pass-123"}, follow=True)
        self.assertRedirects(resp, reverse("home"))
        self.assertContains(resp, "Welcome, Nia")

    def test_login_ignores_external_next(self):
        User.objects.create_user("melo", password="pass12345!")
        resp = self.client.post(reverse("login") + "?next=https://evil.example.com/",
                                {"username": "melo", "password": "pass12345!"})
        self.assertRedirects(resp, reverse("home"))
