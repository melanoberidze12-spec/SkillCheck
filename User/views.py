from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.views.decorators.http import require_POST
from django.shortcuts import render, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.decorators import login_required
from .forms import CustomUserCreationForm

def register(request):
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, f'Welcome, {user.first_name or user.username}! Start with any topic you are studying.')
            return redirect('home')
        else:
            return render(request, 'User/register.html', {'form': form})
    else:
        form = CustomUserCreationForm()
        return render(request, 'User/register.html', {'form': form})

def registration_success(request):
    return redirect('home')




def _lock_key(request, username):
    ip = request.META.get('REMOTE_ADDR', '')
    return f"login-fail:{username.strip().lower()}:{ip}"


def user_login(request):
    error_message = None
    if request.method == "POST":
        username = request.POST.get('username', '')[:150]
        password = request.POST.get('password', '')
        key = _lock_key(request, username)
        failures = cache.get(key, 0)
        if failures >= settings.LOGIN_MAX_FAILURES:
            minutes = settings.LOGIN_LOCKOUT_SECONDS // 60
            error_message = f"Too many wrong attempts. Please wait {minutes} minutes and try again."
            return render(request, 'User/login.html', {'error_message': error_message}, status=429)
        user = authenticate(request, username=username, password=password)
        if user:
            cache.delete(key)
            login(request, user)
            nxt = request.GET.get('next', '')
            if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()},
                                                       require_https=request.is_secure()):
                return redirect(nxt)
            return redirect('home')
        cache.set(key, failures + 1, settings.LOGIN_LOCKOUT_SECONDS)
        error_message = "Invalid username or password"

    return render(request, 'User/login.html', {'error_message': error_message})


@require_POST
def user_logout(request):
    logout(request)
    messages.info(request, 'You are logged out. See you next study session!')
    return redirect('login')


@login_required
def delete_account(request):
    """Delete the account and everything in it (quizzes, results, uploads, Google link).
    Asks for the password, or for the username when the account only signs in with Google."""
    user = request.user
    has_password = user.has_usable_password()
    error = None
    if request.method == 'POST':
        if has_password:
            ok = user.check_password(request.POST.get('password', ''))
            error = None if ok else 'That password is not right.'
        else:
            ok = request.POST.get('confirm', '').strip() == user.username
            error = None if ok else 'Type your username exactly as shown to confirm.'
        if ok:
            logout(request)
            user.delete()
            messages.success(request, 'Your account and all your data have been deleted.')
            return redirect('home')
    return render(request, 'User/delete_account.html',
                  {'has_password': has_password, 'error': error}, status=400 if error else 200)
