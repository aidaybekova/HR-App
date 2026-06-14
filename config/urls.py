"""
URL configuration for config project.
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from django.conf.urls.i18n import i18n_patterns
from django.views.generic.base import RedirectView

urlpatterns = [
    path('i18n/', include('django.conf.urls.i18n')),
    # Convenience shortcut so the profile is reachable at the bare /profile/ URL.
    # The canonical, language-prefixed page lives at accounts:profile; the active
    # language is still resolved from the session/cookie by LocaleMiddleware.
    path('profile/', RedirectView.as_view(pattern_name='accounts:profile', permanent=False)),
]

urlpatterns += i18n_patterns(
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('leave/', include('leave.urls')),
    path('notifications/', include('notifications.urls')),
    path('reports/', include('reports.urls')),
    path('attendance/', include('attendance.urls')),
    path('performance/', include('performance.urls')),
    path('payroll/', include('payroll.urls')),
    path('', include('employees.urls')),
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)