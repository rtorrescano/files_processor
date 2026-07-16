import os
import hashlib
import pandas as pd
import zipfile
import rarfile
import tempfile
import shutil
from datetime import datetime

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, StreamingHttpResponse
from django.core.paginator import Paginator
from django.db import connection
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import UploadedFile, FileProcessingLog, Esquema

# ============================================
# FUNCIONES DE PROCESAMIENTO
# ============================================

def clean_column_name(name):
    import re
    name = re.sub(r'[^a-zA-Z0-9_]', '_', str(name))
    name = name.replace(' ', '_')
    while '__' in name:
        name = name.replace('__', '_')
    name = name.strip('_')
    if name and name[0].isdigit():
        name = f'col_{name}'
    if not name:
        name = 'columna'
    return name.lower()[:63]

def generate_table_name(base_name):
    table_name = clean_column_name(base_name)
    if not table_name:
        table_name = 'tabla_datos'
    
    with connection.cursor() as cursor:
        try:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables 
                    WHERE table_name = %s
                )
            """, [table_name])
            if cursor.fetchone()[0]:
                counter = 2
                while True:
                    new_name = f"{table_name}_{counter}"
                    cursor.execute("""
                        SELECT EXISTS (
                            SELECT 1 FROM information_schema.tables 
                            WHERE table_name = %s
                        )
                    """, [new_name])
                    if not cursor.fetchone()[0]:
                        return new_name
                    counter += 1
        except:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            return f"{table_name}_{timestamp}"
    
    return table_name

def create_table_from_dataframe(table_name, df, esquema_nombre=None):
    """Crea tabla en el esquema especificado"""
    is_postgres = 'postgresql' in connection.settings_dict['ENGINE'].lower()
    
    if not esquema_nombre:
        esquema_nombre = 'public'
    
    with connection.cursor() as cursor:
        # Establecer el esquema
        cursor.execute(f'SET search_path TO "{esquema_nombre}", public')
        
        # Generar columnas
        columns = []
        for col in df.columns:
            col_sanitized = clean_column_name(col)
            
            if pd.api.types.is_integer_dtype(df[col]):
                col_type = 'INTEGER' if not is_postgres else 'BIGINT'
            elif pd.api.types.is_float_dtype(df[col]):
                col_type = 'REAL' if not is_postgres else 'DOUBLE PRECISION'
            elif pd.api.types.is_bool_dtype(df[col]):
                col_type = 'INTEGER' if not is_postgres else 'BOOLEAN'
            elif pd.api.types.is_datetime64_any_dtype(df[col]):
                col_type = 'TEXT' if not is_postgres else 'TIMESTAMP'
            else:
                max_len = df[col].astype(str).str.len().max()
                if pd.isna(max_len) or max_len <= 255:
                    col_type = 'TEXT' if not is_postgres else 'VARCHAR(255)'
                else:
                    col_type = 'TEXT'
            
            columns.append(f'"{col_sanitized}" {col_type}')
        
        # Crear tabla en el esquema
        pk_type = 'SERIAL' if is_postgres else 'INTEGER PRIMARY KEY AUTOINCREMENT'
        create_query = f"""
            CREATE TABLE IF NOT EXISTS "{esquema_nombre}".{table_name} (
                id {pk_type},
                {', '.join(columns)}
            )
        """
        cursor.execute(create_query)
        
        # Insertar datos
        batch_size = 500
        for start in range(0, len(df), batch_size):
            batch = df.iloc[start:start + batch_size]
            values_list = []
            for _, row in batch.iterrows():
                row_values = []
                for col in df.columns:
                    val = row[col]
                    if pd.isna(val):
                        row_values.append('NULL')
                    elif isinstance(val, (int, float)):
                        row_values.append(str(val))
                    elif isinstance(val, datetime):
                        row_values.append(f"'{val.isoformat()}'")
                    else:
                        str_val = str(val).replace("'", "''")
                        row_values.append(f"'{str_val}'")
                values_list.append(f"({', '.join(row_values)})")
            
            if values_list:
                col_names = [f'"{clean_column_name(str(col))}"' for col in df.columns]
                insert_query = f"""
                    INSERT INTO "{esquema_nombre}".{table_name} ({', '.join(col_names)})
                    VALUES {', '.join(values_list)}
                """
                cursor.execute(insert_query)
        
        # Restaurar search_path
        cursor.execute('SET search_path TO public')
        connection.commit()

def process_data_file(file_instance):
    """Procesa archivo CSV o Excel"""
    try:
        file_path = file_instance.file.path
        ext = os.path.splitext(file_instance.file_name)[1].lower()
        
        # Obtener el esquema del archivo
        esquema = file_instance.esquema
        esquema_nombre = esquema.nombre if esquema else None
        
        # Leer archivo
        if ext == '.csv':
            try:
                df = pd.read_csv(file_path, encoding='utf-8')
            except UnicodeDecodeError:
                try:
                    df = pd.read_csv(file_path, encoding='latin-1')
                except:
                    df = pd.read_csv(file_path, encoding='cp1252')
        elif ext in ['.xlsx', '.xls']:
            df = pd.read_excel(file_path)
        else:
            raise ValueError(f"Formato no soportado: {ext}")
        
        if df.empty:
            return {'success': False, 'message': 'El archivo está vacío'}
        
        # Limpiar nombres de columnas
        df.columns = [clean_column_name(str(col)) for col in df.columns]
        
        # Generar nombre de tabla
        table_name = generate_table_name(file_instance.file_name)
        
        # Crear tabla en el esquema
        create_table_from_dataframe(table_name, df, esquema_nombre)
        
        return {
            'success': True,
            'message': f'Tabla "{table_name}" creada en el esquema "{esquema_nombre}" con {len(df)} registros',
            'table_name': table_name,
            'rows': len(df)
        }
    except Exception as e:
        return {'success': False, 'message': f'Error al procesar: {str(e)}'}

def process_archive_file(file_instance):
    """Procesa archivo comprimido ZIP o RAR"""
    try:
        file_path = file_instance.file.path
        ext = os.path.splitext(file_instance.file_name)[1].lower()
        
        # Obtener el esquema del archivo
        esquema = file_instance.esquema
        esquema_nombre = esquema.nombre if esquema else None
        
        temp_dir = tempfile.mkdtemp(prefix='archive_extract_')
        
        if ext == '.zip':
            with zipfile.ZipFile(file_path, 'r') as zip_ref:
                zip_ref.extractall(temp_dir)
        elif ext == '.rar':
            with rarfile.RarFile(file_path) as rar_ref:
                rar_ref.extractall(temp_dir)
        
        # Buscar archivos de datos
        data_files = []
        for root, dirs, files in os.walk(temp_dir):
            for file in files:
                file_ext = os.path.splitext(file)[1].lower()
                if file_ext in ['.csv', '.xlsx', '.xls']:
                    data_files.append(os.path.join(root, file))
        
        if not data_files:
            shutil.rmtree(temp_dir, ignore_errors=True)
            return {'success': False, 'message': 'No se encontraron archivos CSV o Excel'}
        
        tables_created = []
        total_rows = 0
        
        for data_file in data_files:
            try:
                file_ext = os.path.splitext(data_file)[1].lower()
                if file_ext == '.csv':
                    try:
                        df = pd.read_csv(data_file, encoding='utf-8')
                    except:
                        df = pd.read_csv(data_file, encoding='latin-1')
                else:
                    df = pd.read_excel(data_file)
                
                if df.empty:
                    continue
                
                df.columns = [clean_column_name(str(col)) for col in df.columns]
                base_name = os.path.splitext(os.path.basename(data_file))[0]
                table_name = generate_table_name(base_name)
                
                # Crear tabla en el esquema
                create_table_from_dataframe(table_name, df, esquema_nombre)
                
                tables_created.append(table_name)
                total_rows += len(df)
            except Exception as e:
                continue
        
        shutil.rmtree(temp_dir, ignore_errors=True)
        
        if not tables_created:
            return {'success': False, 'message': 'No se pudo procesar ningún archivo'}
        
        file_instance.table_name = tables_created[0]
        file_instance.rows_imported = total_rows
        file_instance.save()
        
        return {
            'success': True,
            'message': f'Procesados {len(tables_created)} archivos en el esquema "{esquema_nombre}", {total_rows} registros',
            'tables': tables_created,
            'rows': total_rows
        }
    except Exception as e:
        return {'success': False, 'message': f'Error: {str(e)}'}

# ============================================
# VISTA DE CARGA DE UN SOLO ARCHIVO
# ============================================

@login_required
def upload_file(request):
    """Vista para cargar un solo archivo con selección de esquema"""
    
    if request.method == 'POST':
        uploaded_file = request.FILES.get('file')
        esquema_id = request.POST.get('esquema')
        
        if not uploaded_file:
            messages.error(request, 'No se seleccionó ningún archivo')
            return redirect('file_management:upload')
        
        if not esquema_id:
            messages.error(request, 'Debes seleccionar un esquema')
            return redirect('file_management:upload')
        
        try:
            esquema = Esquema.objects.get(id=esquema_id, estado='activo')
        except Esquema.DoesNotExist:
            messages.error(request, 'Esquema no válido')
            return redirect('file_management:upload')
        
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in ['.csv', '.xlsx', '.xls', '.zip', '.rar']:
            messages.error(request, 'Tipo de archivo no permitido')
            return redirect('file_management:upload')
        
        try:
            # Guardar archivo
            upload_dir = os.path.join(settings.MEDIA_ROOT, 'uploads')
            os.makedirs(upload_dir, exist_ok=True)
            
            file_path = os.path.join(upload_dir, uploaded_file.name)
            with open(file_path, 'wb+') as destination:
                for chunk in uploaded_file.chunks():
                    destination.write(chunk)
            
            # Calcular hash
            file_hash = hashlib.sha256()
            with open(file_path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    file_hash.update(chunk)
            file_hash = file_hash.hexdigest()
            
            # Crear registro
            file_instance = UploadedFile.objects.create(
                file=uploaded_file,
                file_name=uploaded_file.name,
                file_type=ext[1:],
                file_size=os.path.getsize(file_path),
                uploaded_by=request.user,
                status='processing',
                file_hash=file_hash,
                esquema=esquema
            )
            
            # Procesar archivo
            if ext in ['.zip', '.rar']:
                result = process_archive_file(file_instance)
            else:
                result = process_data_file(file_instance)
            
            if result['success']:
                file_instance.status = 'processed'
                file_instance.table_name = result.get('table_name')
                file_instance.rows_imported = result.get('rows', 0)
                file_instance.processed_at = datetime.now()
                file_instance.save()
                
                messages.success(request, f'✅ {result["message"]}')
                FileProcessingLog.objects.create(
                    file=file_instance,
                    action='upload_success',
                    details=result
                )
            else:
                file_instance.status = 'failed'
                file_instance.error_message = result['message']
                file_instance.save()
                messages.error(request, f'❌ {result["message"]}')
                
        except Exception as e:
            messages.error(request, f'❌ Error: {str(e)}')
        
        return redirect('file_management:file_list')
    
    esquemas = Esquema.objects.filter(estado='activo')
    return render(request, 'file_management/upload.html', {'esquemas': esquemas})

# ============================================
# VISTA FILE_LIST
# ============================================

@login_required
def file_list(request):
    files = UploadedFile.objects.all().select_related('uploaded_by', 'esquema')
    
    file_type = request.GET.get('type')
    if file_type:
        files = files.filter(file_type=file_type)
    
    status_filter = request.GET.get('status')
    if status_filter:
        files = files.filter(status=status_filter)
    
    paginator = Paginator(files, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'file_types': UploadedFile.FILE_TYPES,
        'status_choices': UploadedFile.STATUS_CHOICES,
        'current_type': file_type,
        'current_status': status_filter,
    }
    return render(request, 'file_management/file_list.html', context)

# ============================================
# GESTIÓN DE ESQUEMAS
# ============================================

@login_required
def gestion_esquemas(request):
    esquemas = Esquema.objects.all().select_related('creado_por')
    return render(request, 'file_management/gestion_esquemas.html', {'esquemas': esquemas})

@login_required
def crear_esquema(request):
    if request.method == 'POST':
        nombre = request.POST.get('nombre')
        descripcion = request.POST.get('descripcion')
        estado = request.POST.get('estado', 'activo')
        
        if not nombre:
            messages.error(request, 'El nombre del esquema es requerido')
            return redirect('file_management:gestion_esquemas')
        
        try:
            import re
            if not re.match(r'^[a-zA-Z][a-zA-Z0-9_]*$', nombre):
                messages.error(request, 'El nombre solo puede contener letras, números y guión bajo')
                return redirect('file_management:gestion_esquemas')
            
            with connection.cursor() as cursor:
                cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{nombre}"')
            
            esquema = Esquema.objects.create(
                nombre=nombre,
                descripcion=descripcion,
                estado=estado,
                creado_por=request.user
            )
            
            messages.success(request, f'✅ Esquema "{nombre}" creado exitosamente')
        except Exception as e:
            messages.error(request, f'❌ Error: {str(e)}')
        
        return redirect('file_management:gestion_esquemas')
    
    return redirect('file_management:gestion_esquemas')

@login_required
def eliminar_esquema(request, esquema_id):
    esquema = get_object_or_404(Esquema, id=esquema_id)
    
    try:
        with connection.cursor() as cursor:
            cursor.execute(f'DROP SCHEMA IF EXISTS "{esquema.nombre}" CASCADE')
        
        esquema.archivos.all().delete()
        esquema.delete()
        
        messages.success(request, f'✅ Esquema "{esquema.nombre}" eliminado')
    except Exception as e:
        messages.error(request, f'❌ Error: {str(e)}')
    
    return redirect('file_management:gestion_esquemas')

@login_required
def ver_esquema(request, esquema_id):
    esquema = get_object_or_404(Esquema, id=esquema_id)
    archivos = esquema.get_archivos()
    tablas = esquema.get_tablas()
    
    context = {
        'esquema': esquema,
        'archivos': archivos,
        'tablas': tablas,
    }
    return render(request, 'file_management/ver_esquema.html', context)

# ============================================
# OTRAS VISTAS
# ============================================

@login_required
def view_table(request, table_name):
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables 
                    WHERE table_name = %s
                )
            """, [table_name])
            if not cursor.fetchone()[0]:
                messages.error(request, 'La tabla no existe')
                return redirect('file_management:file_list')
            
            cursor.execute("""
                SELECT column_name, data_type 
                FROM information_schema.columns 
                WHERE table_name = %s
                ORDER BY ordinal_position
            """, [table_name])
            columns = cursor.fetchall()
            
            page = int(request.GET.get('page', 1))
            per_page = 50
            offset = (page - 1) * per_page
            
            cursor.execute(f"""
                SELECT * FROM {table_name}
                ORDER BY id
                LIMIT {per_page} OFFSET {offset}
            """)
            rows = cursor.fetchall()
            
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            total = cursor.fetchone()[0]
        
        context = {
            'table_name': table_name,
            'columns': columns,
            'rows': rows,
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': (total + per_page - 1) // per_page,
        }
        return render(request, 'file_management/table_view.html', context)
    except Exception as e:
        messages.error(request, f'Error: {str(e)}')
        return redirect('file_management:file_list')

@login_required
def export_table(request, table_name):
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT * FROM {table_name}")
            rows = cursor.fetchall()
            cursor.execute(f"""
                SELECT column_name FROM information_schema.columns 
                WHERE table_name = %s ORDER BY ordinal_position
            """, [table_name])
            columns = [col[0] for col in cursor.fetchall()]
        
        df = pd.DataFrame(rows, columns=columns)
        
        response = StreamingHttpResponse(
            streaming_content=df.to_csv(index=False, chunksize=1000),
            content_type='text/csv; charset=utf-8'
        )
        response['Content-Disposition'] = f'attachment; filename="{table_name}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv"'
        return response
    except Exception as e:
        messages.error(request, f'Error: {str(e)}')
        return redirect('file_management:file_list')

@login_required
def delete_file(request, file_id):
    file_instance = get_object_or_404(UploadedFile, id=file_id)
    
    if request.method == 'POST':
        try:
            if file_instance.table_name:
                with connection.cursor() as cursor:
                    cursor.execute(f"DROP TABLE IF EXISTS {file_instance.table_name} CASCADE")
                    connection.commit()
            
            if file_instance.file:
                file_instance.file.delete(save=False)
            
            file_instance.delete()
            messages.success(request, 'Archivo eliminado correctamente')
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
        
        return redirect('file_management:file_list')
    
    return render(request, 'file_management/confirm_delete.html', {'file': file_instance})

# ============================================
# API REST
# ============================================

@api_view(['GET'])
def api_files(request):
    files = UploadedFile.objects.all()
    data = [{
        'id': f.id,
        'file_name': f.file_name,
        'file_type': f.file_type,
        'status': f.status,
        'table_name': f.table_name,
        'rows_imported': f.rows_imported,
        'uploaded_at': f.uploaded_at.isoformat()
    } for f in files]
    return Response(data)

@api_view(['GET'])
def api_tables(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public' OR table_schema = 'main'
                AND table_name NOT LIKE 'django_%'
                AND table_name NOT LIKE 'auth_%'
                AND table_name NOT LIKE 'core_%'
                AND table_name NOT LIKE 'sqlite_%'
            """)
            tables = [row[0] for row in cursor.fetchall()]
        return Response({'tables': tables})
    except:
        return Response({'tables': []})

@api_view(['GET'])
def api_table_data(request, table_name):
    page = int(request.GET.get('page', 1))
    per_page = int(request.GET.get('per_page', 50))
    offset = (page - 1) * per_page
    
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables 
                    WHERE table_name = %s
                )
            """, [table_name])
            if not cursor.fetchone()[0]:
                return Response({'error': 'Tabla no encontrada'}, status=404)
            
            cursor.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = %s 
                ORDER BY ordinal_position
            """, [table_name])
            columns = [col[0] for col in cursor.fetchall()]
            
            cursor.execute(f"""
                SELECT * FROM {table_name}
                ORDER BY id
                LIMIT {per_page} OFFSET {offset}
            """)
            rows = cursor.fetchall()
            
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            total = cursor.fetchone()[0]
        
        data = [dict(zip(columns, row)) for row in rows]
        
        return Response({
            'columns': columns,
            'data': data,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': (total + per_page - 1) // per_page
        })
    except Exception as e:
        return Response({'error': str(e)}, status=500)
