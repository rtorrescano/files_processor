from django.db import models
from django.contrib.auth.models import User
import os
import re


class Esquema(models.Model):
    """Modelo para gestionar esquemas en PostgreSQL"""

    ESTADO_CHOICES = [
        ('activo', 'Activo'),
        ('inactivo', 'Inactivo'),
        ('archivado', 'Archivado'),
    ]

    nombre = models.CharField(max_length=63, unique=True, help_text="Nombre del esquema en PostgreSQL")
    descripcion = models.TextField(blank=True, null=True, help_text="Descripcion del esquema")
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='activo')
    creado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='esquemas_creados')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'esquemas'
        ordering = ['-creado_en']
        indexes = [
            models.Index(fields=['nombre']),
            models.Index(fields=['estado']),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.estado})"

    def save(self, *args, **kwargs):
        if not re.match(r'^[a-zA-Z][a-zA-Z0-9_]*$', self.nombre):
            raise ValueError('El nombre del esquema solo puede contener letras, numeros y guion bajo')
        super().save(*args, **kwargs)

    def get_tablas(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s
                AND table_name NOT LIKE 'django_%%'
                AND table_name NOT LIKE 'auth_%%'
            """, [self.nombre])
            return [row[0] for row in cursor.fetchall()]

    def get_archivos(self):
        return UploadedFile.objects.filter(esquema=self)


class UploadedFile(models.Model):
    FILE_TYPES = [
        ('csv', 'CSV'),
        ('xlsx', 'Excel'),
        ('xls', 'Excel'),
        ('zip', 'ZIP'),
        ('rar', 'RAR'),
    ]

    STATUS_CHOICES = [
        ('uploaded', 'Subido'),
        ('processing', 'Procesando'),
        ('processed', 'Procesado'),
        ('failed', 'Fallo'),
    ]

    file = models.FileField(upload_to='uploads/%Y/%m/%d/')
    file_name = models.CharField(max_length=255)
    file_type = models.CharField(max_length=10, choices=FILE_TYPES)
    file_size = models.BigIntegerField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='uploaded')
    is_archive = models.BooleanField(default=False)
    table_name = models.CharField(max_length=255, null=True, blank=True)
    rows_imported = models.IntegerField(default=0)
    error_message = models.TextField(null=True, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    file_hash = models.CharField(max_length=64, unique=True)

    esquema = models.ForeignKey(
        'Esquema',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='archivos',
        help_text="Esquema al que pertenece este archivo"
    )

    class Meta:
        db_table = 'uploaded_files'
        ordering = ['-uploaded_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['file_type']),
            models.Index(fields=['uploaded_at']),
            models.Index(fields=['esquema']),
        ]

    def __str__(self):
        return f"{self.file_name} - {self.status}"

    def save(self, *args, **kwargs):
        if not self.file_name:
            self.file_name = os.path.basename(self.file.name)
        if not self.file_size and self.file:
            self.file_size = self.file.size
        super().save(*args, **kwargs)


class FileProcessingLog(models.Model):
    file = models.ForeignKey(UploadedFile, on_delete=models.CASCADE, related_name='logs')
    action = models.CharField(max_length=100)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'file_processing_logs'
        ordering = ['-created_at']
