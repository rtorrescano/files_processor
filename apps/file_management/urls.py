from django.urls import path
from . import views

app_name = 'file_management'

urlpatterns = [
    # Vistas principales
    path('', views.file_list, name='file_list'),
    path('upload/', views.upload_file, name='upload'),
    path('files/', views.file_list, name='files'),
    
    # Gestión de Esquemas
    path('esquemas/', views.gestion_esquemas, name='gestion_esquemas'),
    path('crear-esquema/', views.crear_esquema, name='crear_esquema'),
    path('eliminar-esquema/<int:esquema_id>/', views.eliminar_esquema, name='eliminar_esquema'),
    path('ver-esquema/<int:esquema_id>/', views.ver_esquema, name='ver_esquema'),
    
    # Visualización de tablas
    path('table/<str:table_name>/', views.view_table, name='view_table'),
    
    # Exportación
    path('export/<str:table_name>/', views.export_table, name='export_table'),
    
    # Eliminación
    path('delete/<int:file_id>/', views.delete_file, name='delete_file'),
    
    # API endpoints
    path('api/files/', views.api_files, name='api_files'),
    path('api/tables/', views.api_tables, name='api_tables'),
    path('api/table/<str:table_name>/', views.api_table_data, name='api_table_data'),
]
