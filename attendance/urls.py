"""URL routes for the attendance app."""
from django.urls import path
from . import views

app_name = 'attendance'

urlpatterns = [
    # Personal
    path('my/', views.my_attendance, name='my_attendance'),
    path('clock-in/', views.clock_in, name='clock_in'),
    path('clock-out/', views.clock_out, name='clock_out'),

    # Manager
    path('team/', views.team_attendance, name='team'),

    # HR
    path('all/', views.all_attendance, name='all'),
    path('export/', views.export_csv, name='export'),
]