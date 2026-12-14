"""
URL configuration for ssc project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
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
from django.urls import path, include   
from django.conf import settings
from django.conf.urls.static import static
from web import views as web_views

from django.http import HttpResponse   # 👈 add this import

def validation_file(request):
        return HttpResponse(
         "C57323CB23BD517259FD2C5242DAE41F2B37DA1EC415D1B03138F8766F86C7C7\nsectigo.com\n20250911115349am",
          content_type="text/plain"
       )  



urlpatterns = [
    path("sscegovadmin/", admin.site.urls),
    path("", include("web.urls")),
    path("exam/", include("exam.urls")),
    path("accounts/", include("registration.backends.simple.urls")),
    path("captcha/refresh/", web_views.login_captcha_refresh, name="captcha-refresh"),
    path("captcha/", include("captcha.urls")),
    path("api/integrations/", include("integrations.urls")),

    path(".well-known/pki-validation/17184DA9C3A1EFE2D8422CDA551CA59E.txt", validation_file),

]+static(settings.STATIC_URL,document_root=settings.STATIC_ROOT)+static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# static() adds nothing when DEBUG is False, so uploaded media (service logos,
# cover images) 404ed without a front-end web server. Serve it explicitly; where
# nginx already maps MEDIA_URL it answers first and this route is never reached.
from django.urls import re_path
from django.http import Http404 as _Http404
from django.views.static import serve as _serve_static


def _serve_media(request, path, document_root=None):
    # class videos are streamed through an access-checked view, never by raw URL
    if path.startswith("media/onlineclass/videos/"):
        raise _Http404("Not found")
    return _serve_static(request, path, document_root=document_root)


urlpatterns += [
    re_path(r"^%s(?P<path>.*)$" % settings.MEDIA_URL.lstrip("/"), _serve_media,
            {"document_root": settings.MEDIA_ROOT}),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
