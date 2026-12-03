from django.urls import path

from . import views

urlpatterns = [
    path('auth/login/', views.LoginView.as_view(), name='login'),
    path('projects/', views.ProjectListView.as_view(), name='project-list'),
    path(
        'projects/<int:pk>/',
        views.ProjectDetailView.as_view(),
        name='project-detail',
    ),
    path(
        'projects/<int:project_id>/scans/',
        views.ScanListView.as_view(),
        name='scan-list',
    ),
    path(
        'projects/<int:project_id>/scans/<int:scan_id>/findings/',
        views.FindingListView.as_view(),
        name='finding-list',
    ),
    path('projects/<int:project_id>/index/', views.IndexView.as_view(), name='project-index'),
    path('projects/<int:project_id>/chat/', views.ChatView.as_view(), name='project-chat'),
    path('projects/<int:project_id>/repository/', views.RepositoryView.as_view(), name='project-repository'),
    path('projects/<int:project_id>/settings/', views.ProjectSettingsView.as_view(), name='project-settings'),
    path('projects/<int:project_id>/sync/', views.SyncView.as_view(), name='project-sync'),
]
