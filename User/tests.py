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
            "password1": "Str0ng-pass-123", "password2": "Str0ng-pass-123", "agree": "on"}, follow=True)
        self.assertRedirects(resp, reverse("home"))
        self.assertContains(resp, "Welcome, Nia")

    def test_register_requires_privacy_agreement(self):
        resp = self.client.post(reverse("register"), {
            "username": "newbie", "first_name": "Nia", "last_name": "B", "email": "n@example.com",
            "password1": "Str0ng-pass-123", "password2": "Str0ng-pass-123"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Please accept the privacy policy")
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_login_ignores_external_next(self):
        User.objects.create_user("melo", password="pass12345!")
        resp = self.client.post(reverse("login") + "?next=https://evil.example.com/",
                                {"username": "melo", "password": "pass12345!"})
        self.assertRedirects(resp, reverse("home"))


GOOGLE = {
    "GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
    "GOOGLE_CLIENT_SECRET": "test-secret",
    "SOCIALACCOUNT_PROVIDERS": {"google": {
        "APPS": [{"client_id": "test-client-id.apps.googleusercontent.com", "secret": "test-secret", "key": ""}],
        "SCOPE": ["profile", "email"], "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True}},
}


class GoogleSignInTests(TestCase):
    def test_no_button_without_keys(self):
        with self.settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET=""):
            self.assertNotContains(self.client.get(reverse("login")), "with Google")

    def test_buttons_and_redirect_to_google(self):
        from urllib.parse import parse_qs, urlparse
        with self.settings(**GOOGLE):
            self.assertContains(self.client.get(reverse("login")), "Log in with Google")
            self.assertContains(self.client.get(reverse("register")), "Sign up with Google")
            # A plain GET doesn't send anyone to Google (protects against login CSRF)...
            get = self.client.get("/accounts/google/login/")
            self.assertEqual(get.status_code, 200)
            # ...the button's POST does, with PKCE and a state value.
            resp = self.client.post("/accounts/google/login/")
            self.assertEqual(resp.status_code, 302)
            url = urlparse(resp["Location"])
            q = parse_qs(url.query)
            self.assertEqual(url.netloc, "accounts.google.com")
            self.assertEqual(q["client_id"], [GOOGLE["GOOGLE_CLIENT_ID"]])
            self.assertIn("code_challenge", q)
            self.assertIn("state", q)
            self.assertTrue(q["redirect_uri"][0].endswith("/accounts/google/login/callback/"))

    def test_allauth_password_pages_point_to_ours(self):
        self.assertRedirects(self.client.get("/accounts/login/"), reverse("login"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/accounts/signup/"), reverse("register"), fetch_redirect_response=False)

    def _google_login(self, uid, email, first="Ana"):
        from allauth.account.models import EmailAddress
        from allauth.core import context
        from allauth.socialaccount.helpers import complete_social_login
        from allauth.socialaccount.models import SocialAccount, SocialLogin
        from django.contrib.auth.models import AnonymousUser
        from django.contrib.messages.middleware import MessageMiddleware
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory
        request = RequestFactory().get("/accounts/google/login/callback/")
        SessionMiddleware(lambda r: None).process_request(request)
        MessageMiddleware(lambda r: None).process_request(request)
        request.user = AnonymousUser()
        from allauth.socialaccount.adapter import get_adapter
        with context.request_context(request):
            provider = get_adapter().get_provider(request, "google")
        sociallogin = SocialLogin(
            provider=provider,
            user=User(email=email, first_name=first),
            account=SocialAccount(provider="google", uid=uid, extra_data={"email": email, "given_name": first}),
            email_addresses=[EmailAddress(email=email, verified=True, primary=True)])
        with context.request_context(request):
            resp = complete_social_login(request, sociallogin)
        return request, resp

    def test_first_google_login_creates_account_then_logs_in(self):
        with self.settings(**GOOGLE):
            request, resp = self._google_login("g-1", "ana@gmail.com")
            user = User.objects.get(email="ana@gmail.com")
            self.assertEqual(user.first_name, "Ana")
            self.assertFalse(user.has_usable_password())
            self.assertEqual(request.session["_auth_user_id"], str(user.pk))
            self.assertEqual(resp.status_code, 302)
            self._google_login("g-1", "ana@gmail.com")
            self.assertEqual(User.objects.filter(email="ana@gmail.com").count(), 1)

    def test_google_does_not_take_over_a_password_account(self):
        User.objects.create_user("someone", email="ana@gmail.com", password="pass12345!")
        with self.settings(**GOOGLE):
            request, resp = self._google_login("g-2", "ana@gmail.com")
        self.assertEqual(User.objects.count(), 1)
        self.assertNotIn("_auth_user_id", request.session)
        # The student is sent to the "finish signing up" page (log in with the password, or use another email).
        self.assertEqual((resp.status_code, resp["Location"]), (302, reverse("socialaccount_signup")))


class DeleteAccountTests(TestCase):
    def setUp(self):
        from quizapp.models import Quiz
        self.user = User.objects.create_user('sam', 'sam@example.com', 'pw-12345-long')
        Quiz.objects.create(creator=self.user, topic='Biology', num_questions=1, question_type='mcq')

    def test_needs_login(self):
        resp = self.client.get(reverse('delete_account'))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(User.objects.filter(username='sam').exists())

    def test_get_does_not_delete(self):
        self.client.login(username='sam', password='pw-12345-long')
        resp = self.client.get(reverse('delete_account'))
        self.assertContains(resp, 'Delete everything')
        self.assertTrue(User.objects.filter(username='sam').exists())

    def test_wrong_password_keeps_account(self):
        self.client.login(username='sam', password='pw-12345-long')
        resp = self.client.post(reverse('delete_account'), {'password': 'nope'})
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(User.objects.filter(username='sam').exists())

    def test_right_password_deletes_everything(self):
        from quizapp.models import Quiz
        self.client.login(username='sam', password='pw-12345-long')
        resp = self.client.post(reverse('delete_account'), {'password': 'pw-12345-long'})
        self.assertRedirects(resp, reverse('home'), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(username='sam').exists())
        self.assertEqual(Quiz.objects.count(), 0)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_google_only_account_confirms_with_username(self):
        self.user.set_unusable_password(); self.user.save()
        self.client.force_login(self.user)
        self.client.post(reverse('delete_account'), {'confirm': 'wrong'})
        self.assertTrue(User.objects.filter(username='sam').exists())
        self.client.post(reverse('delete_account'), {'confirm': 'sam'})
        self.assertFalse(User.objects.filter(username='sam').exists())


class PrivacyPageTests(TestCase):
    def test_privacy_page_public_and_linked(self):
        resp = self.client.get(reverse('privacy'))
        self.assertContains(resp, 'Privacy &amp; your data')
        self.assertContains(resp, 'never sold')
        self.assertContains(self.client.get(reverse('login')), reverse('privacy'))
