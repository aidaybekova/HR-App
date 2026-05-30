"""URL routes for the reports app."""
from django.urls import path
from . import views

app_name = 'reports'

urlpatterns = [
    path('', views.report_dashboard, name='dashboard'),
    path('export/employees/', views.export_employees_csv, name='export_employees'),
    path('export/leave/', views.export_leave_csv, name='export_leave'),
]