"""URL routes for the payroll app."""
from django.urls import path
from . import views

app_name = 'payroll'

urlpatterns = [
    # HR Admin — salary profiles
    path('salaries/', views.salary_list, name='salary_list'),
    path('salaries/<int:employee_id>/edit/', views.salary_edit, name='salary_edit'),

    # HR Admin — payroll periods
    path('', views.period_list, name='period_list'),
    path('periods/new/', views.period_create, name='period_create'),
    path('periods/<int:pk>/', views.period_detail, name='period_detail'),
    path('periods/<int:pk>/process/', views.process_period, name='process_period'),
    path('periods/<int:pk>/mark-paid/', views.mark_paid, name='mark_paid'),
    path('periods/<int:pk>/export/pdf/', views.period_pdf, name='period_pdf'),
    path('periods/<int:pk>/export/xlsx/', views.period_xlsx, name='period_xlsx'),

    # Payslips
    path('payslips/<int:pk>/', views.payslip_detail, name='payslip_detail'),
    path('payslips/<int:pk>/pdf/', views.payslip_pdf, name='payslip_pdf'),

    # Personal
    path('my/', views.my_payslips, name='my_payslips'),
]