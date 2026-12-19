
from django.contrib import admin
from django.urls import path, include
from django.views.generic import TemplateView
from django.conf import settings
from django.conf.urls.static import static
from . import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path(
        'site-preview/customer/',
        views.customer_portal_preview,
        name='admin_customer_preview',
    ),
    path(
        'site-preview/customer/profile/',
        views.customer_profile_preview,
        name='admin_customer_profile_preview',
    ),
    path(
        'site-preview/provider/',
        views.provider_portal_preview,
        name='admin_provider_preview',
    ),
    path(
        'site-preview/provider/<str:section>/',
        views.provider_portal_preview,
        name='admin_provider_preview_section',
    ),
    path(
        'site-preview/login/',
        views.login_page_preview,
        name='admin_login_preview',
    ),
    path('users/', include('users.urls')),
    path('customers/', include('customers.urls')),
    path('servicers/', include('servicers.urls')),
    path('notifications/', include('notifications.urls')),
    path('about/', TemplateView.as_view(template_name='about.html'), name='about_us'),
    path('contact/', views.contact_view, name='contact_us'),
    path('', TemplateView.as_view(template_name='landing.html'), name='home'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
