from django.urls import path
from . import views

app_name = 'employees'

urlpatterns = [
    path('', views.home, name='home'),

    # Employees
    path('employees/', views.employee_list, name='list'),
    path('employees/new/', views.employee_create, name='create'),
    path('employees/<str:employee_id>/', views.employee_detail, name='detail'),
    path('employees/<str:employee_id>/edit/', views.employee_edit, name='edit'),

    # Departments
    path('departments/', views.department_list, name='dept_list'),
    path('departments/new/', views.department_create, name='dept_create'),
    path('departments/<str:code>/', views.department_detail, name='dept_detail'),

    # Positions
    path('positions/', views.position_list, name='pos_list'),
    path('positions/new/', views.position_create, name='pos_create'),
    path('positions/<int:pk>/', views.position_detail, name='pos_detail'),
]