"""URL routes for the performance app."""
from django.urls import path
from . import views

app_name = 'performance'

urlpatterns = [
    # HR Admin
    path('', views.cycle_list, name='cycle_list'),
    path('cycles/new/', views.cycle_create, name='cycle_create'),
    path('cycles/<int:pk>/', views.cycle_detail, name='cycle_detail'),
    path('cycles/<int:pk>/spawn/', views.spawn_reviews, name='spawn_reviews'),

    # Personal & manager
    path('my/', views.my_reviews, name='my_reviews'),
    path('team/', views.team_reviews, name='team_reviews'),

    # Review detail (everyone — visibility checked in view)
    path('reviews/<int:pk>/', views.review_detail, name='review_detail'),

    # KPI actions (managers/HR)
    path('reviews/<int:pk>/kpi/add/', views.kpi_add, name='kpi_add'),
    path('reviews/<int:pk>/kpi/<int:kpi_id>/delete/', views.kpi_delete, name='kpi_delete'),

    # Status transitions
    path('reviews/<int:pk>/start-review/', views.start_manager_review, name='start_manager_review'),
    path('reviews/<int:pk>/complete/', views.complete_review, name='complete_review'),

    # AI actions (will work once API is sorted)
    path('reviews/<int:pk>/ai-suggest-kpis/', views.ai_suggest_kpis, name='ai_suggest_kpis'),
    path('reviews/<int:pk>/ai-score/', views.ai_score, name='ai_score'),
    path('reviews/<int:pk>/ai-summary/', views.ai_summary, name='ai_summary'),
]