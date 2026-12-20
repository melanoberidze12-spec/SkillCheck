from django.conf import settings
from django.shortcuts import render


class FriendlyNotFoundMiddleware:
    """While developing (DEBUG on), show SkillCheck's own 404 page instead of Django's yellow debug page.

    Set SHOW_DEBUG_404=True in .env to get Django's detailed page back.
    On the live site (DEBUG off) Django already uses templates/404.html, so this does nothing there.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (settings.DEBUG and not getattr(settings, 'SHOW_DEBUG_404', False)
                and response.status_code == 404
                and 'text/html' in response.get('Content-Type', '')
                and not request.path.startswith('/' + settings.STATIC_URL.lstrip('/'))):
            return render(request, '404.html', status=404)
        return response
