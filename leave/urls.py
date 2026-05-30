from django.urls import path
from . import views

app_name = 'leave'

urlpatterns = [
    # Personal
    path('my/',         views.my_leave,           name='my_leave'),
    path('request/',    views.request_leave,      name='request'),
    path('<int:pk>/',   views.leave_detail,       name='detail'),
    path('<int:pk>/cancel/', views.cancel_leave,  name='cancel'),

    # Manager
    path('inbox/',                  views.approval_inbox, name='inbox'),
    path('<int:pk>/approve/',       views.approve_leave,  name='approve'),
    path('<int:pk>/reject/',        views.reject_leave,   name='reject'),

    # HR
    path('all/',        views.all_leave,          name='all'),
]