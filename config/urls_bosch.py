from django.urls import path

from apps.security import views as sso

from .urls import urlpatterns as app_urls

urlpatterns = [
    path("sso/login/", sso.sign_in, name="bosch_login"),
    path("sso/start/", sso.start, name="bosch_start"),
    path("sso/callback/", sso.callback, name="bosch_callback"),
    path("sso/logout/", sso.sign_out, name="bosch_logout"),
    *app_urls,
]
