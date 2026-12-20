"""
URL configuration for SkillCheck project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import path, include
from quizapp import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('quiz/', include('quizapp.urls')),
    path('my-quizzes/', views.my_quizzes, name='my_quizzes'),
    path('about/', views.about, name='about'),
    path('case-study/', views.case_study, name='case_study'),
    path('demo.mp4', views.demo_video, name='demo_video'),
    path('welcome/', views.welcome, name='welcome'),
    path('user/', include('User.urls')),

]

if settings.DEBUG:
    # See the custom error pages while developing: /preview-error/404/, 403, 400, 419, 500
    urlpatterns += [path('preview-error/<int:code>/', views.preview_error)]

if 'debug_toolbar' in settings.INSTALLED_APPS:
    urlpatterns += [path('__debug__/', include('debug_toolbar.urls'))]
