from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter


class AccountAdapter(DefaultAccountAdapter):
    """Password sign-up and login use SkillCheck's own pages (with login lockout), not allauth's."""

    def is_open_for_signup(self, request):
        return False


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    """Anyone may create an account with Google."""

    def is_open_for_signup(self, request, sociallogin):
        return True
