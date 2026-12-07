from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = 'complaints'

urlpatterns = [
    path('', views.my_complaints, name='list'),
    path('new/', views.create_complaint, name='create'),
    path('<int:pk>/', views.complaint_details, name='detail'),
    path('history/', views.complaint_history, name='history'),
    path('group/<uuid:group_id>/', views.complaint_group, name='group'),

    # Legacy URL redirects (301 Permanent) for backward compatibility
    path(
        'my-complaints/',
        RedirectView.as_view(pattern_name='complaints:list', permanent=True),
        name='legacy_list',
    ),
    path(
        'details/<int:pk>/',
        RedirectView.as_view(pattern_name='complaints:detail', permanent=True),
        name='legacy_detail',
    ),
]
