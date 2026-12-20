from django.urls import path
from . import views

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', views.user_login, name='login'),
    path('logout/', views.user_logout, name='logout'),
    path('delete/', views.delete_account, name='delete_account'),
    path('registration-success/', views.registration_success, name='registration_success'),
]
