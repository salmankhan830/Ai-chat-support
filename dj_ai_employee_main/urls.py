"""
URL configuration for dj_ai_employee_main project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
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


from django.contrib import admin
from django.urls import path
from django.urls import include
from django.contrib.auth import views as auth_views
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='login', permanent=False)) ,
    path('admin/', admin.site.urls),
    path('login/', auth_views.LoginView.as_view(template_name='Login.html') ,name='login'),
    path('logout/',auth_views.LogoutView.as_view(),name='logout'),
    path('order/', include('orders.urls')),
    path('support/', include('support.urls')),
]
