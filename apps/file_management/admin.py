from django.contrib import admin
from .models import UploadedFile, FileProcessingLog

@admin.register(UploadedFile)
class UploadedFileAdmin(admin.ModelAdmin):
    list_display = ['file_name', 'file_type', 'status', 'rows_imported', 'uploaded_at']
    list_filter = ['status', 'file_type', 'uploaded_at']
    search_fields = ['file_name', 'table_name']

@admin.register(FileProcessingLog)
class FileProcessingLogAdmin(admin.ModelAdmin):
    list_display = ['file', 'action', 'created_at']
    list_filter = ['action', 'created_at']
