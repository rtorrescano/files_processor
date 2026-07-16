import pandas as pd
import re
from datetime import datetime
from typing import Dict, List, Any, Tuple

class DataValidator:
    """Valida y limpia datos antes de importar"""
    
    def __init__(self, df: pd.DataFrame):
        self.df = df
        self.errors = []
        self.warnings = []
        self.corrections = []
        
    def validate(self) -> Dict[str, Any]:
        """Ejecuta todas las validaciones"""
        self._check_empty_data()
        self._check_column_names()
        self._check_data_types()
        self._check_null_values()
        self._check_duplicates()
        self._check_outliers()
        
        return {
            'is_valid': len(self.errors) == 0,
            'errors': self.errors,
            'warnings': self.warnings,
            'corrections': self.corrections,
            'summary': {
                'total_rows': len(self.df),
                'total_columns': len(self.df.columns),
                'null_cells': self.df.isnull().sum().sum(),
                'duplicate_rows': self.df.duplicated().sum()
            }
        }
    
    def _check_empty_data(self):
        """Verifica que el DataFrame no esté vacío"""
        if self.df.empty:
            self.errors.append('El archivo está vacío o no contiene datos válidos')
        elif len(self.df) < 1:
            self.errors.append('El archivo no tiene suficientes filas de datos')
    
    def _check_column_names(self):
        """Verifica los nombres de las columnas"""
        invalid_cols = []
        for col in self.df.columns:
            if not col or str(col).strip() == '':
                invalid_cols.append(col)
            elif len(str(col)) > 63:
                self.warnings.append(f'Columna "{col}" excede los 63 caracteres, será truncada')
        
        # Verificar columnas duplicadas
        duplicate_cols = self.df.columns[self.df.columns.duplicated()]
        if len(duplicate_cols) > 0:
            self.warnings.append(f'Columnas duplicadas: {list(duplicate_cols)}')
    
    def _check_data_types(self):
        """Verifica y corrige tipos de datos"""
        for col in self.df.columns:
            non_null = self.df[col].dropna()
            if len(non_null) == 0:
                continue
                
            # Intentar convertir a datetime
            try:
                pd.to_datetime(non_null)
                self.corrections.append(f'Columna "{col}" convertida a fecha/hora')
            except:
                pass
            
            # Intentar convertir a numérico
            try:
                numeric_vals = pd.to_numeric(non_null)
                self.corrections.append(f'Columna "{col}" convertida a numérico')
            except:
                pass
    
    def _check_null_values(self):
        """Verifica valores nulos"""
        null_counts = self.df.isnull().sum()
        for col, count in null_counts.items():
            if count > 0:
                percentage = (count / len(self.df)) * 100
                if percentage > 50:
                    self.errors.append(
                        f'Columna "{col}" tiene {percentage:.1f}% de valores nulos'
                    )
                elif percentage > 20:
                    self.warnings.append(
                        f'Columna "{col}" tiene {percentage:.1f}% de valores nulos'
                    )
    
    def _check_duplicates(self):
        """Verifica filas duplicadas"""
        duplicates = self.df.duplicated()
        if duplicates.any():
            count = duplicates.sum()
            self.warnings.append(f'Se encontraron {count} filas duplicadas')
    
    def _check_outliers(self):
        """Detecta valores atípicos en columnas numéricas"""
        numeric_cols = self.df.select_dtypes(include=['int64', 'float64']).columns
        for col in numeric_cols:
            col_data = self.df[col].dropna()
            if len(col_data) < 3:
                continue
                
            Q1 = col_data.quantile(0.25)
            Q3 = col_data.quantile(0.75)
            IQR = Q3 - Q1
            
            if IQR == 0:
                continue
                
            lower_bound = Q1 - 1.5 * IQR
            upper_bound = Q3 + 1.5 * IQR
            
            outliers = col_data[(col_data < lower_bound) | (col_data > upper_bound)]
            if len(outliers) > 0:
                self.warnings.append(
                    f'Columna "{col}" tiene {len(outliers)} valores atípicos'
                )
    
    def get_clean_data(self) -> pd.DataFrame:
        """Retorna el DataFrame limpio"""
        df_clean = self.df.copy()
        
        # Limpiar nombres de columnas
        df_clean.columns = [
            self._clean_column_name(str(col)) for col in df_clean.columns
        ]
        
        # Limpiar strings
        for col in df_clean.select_dtypes(include=['object']).columns:
            df_clean[col] = df_clean[col].str.strip()
            df_clean[col] = df_clean[col].replace(r'^\s*$', pd.NA, regex=True)
        
        return df_clean
    
    def _clean_column_name(self, name: str) -> str:
        """Limpia el nombre de columna"""
        # Eliminar caracteres especiales
        name = re.sub(r'[^\w\s]', '', name)
        # Reemplazar espacios por _
        name = name.replace(' ', '_')
        # Eliminar múltiples _
        name = re.sub(r'_+', '_', name)
        # Eliminar _ al inicio y final
        name = name.strip('_')
        # Si comienza con número, agregar prefijo
        if name and name[0].isdigit():
            name = f'col_{name}'
        # Si está vacío, usar nombre genérico
        if not name:
            name = 'columna'
        return name.lower()[:63]