from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='citizen_dashboard', permanent=False), name='home'),
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('citizen/', include('citizen.urls')),
    path('complaints/', include('complaints.urls')),
    path('notifications/', include('notifications.urls')),
]
