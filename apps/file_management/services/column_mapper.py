import pandas as pd
from typing import Dict, List, Any, Optional

class ColumnMapper:
    """Mapea columnas del archivo a columnas de la base de datos"""
    
    def __init__(self, df: pd.DataFrame):
        self.df = df
        self.mapping = {}
        self.unmapped_columns = []
        
    def auto_map(self) -> Dict[str, str]:
        """Intenta mapear automáticamente las columnas"""
        common_mappings = {
            'nombre': 'nombre',
            'name': 'nombre',
            'nombres': 'nombre',
            'apellido': 'apellido',
            'last_name': 'apellido',
            'email': 'email',
            'correo': 'email',
            'telefono': 'telefono',
            'phone': 'telefono',
            'direccion': 'direccion',
            'address': 'direccion',
            'ciudad': 'ciudad',
            'city': 'ciudad',
            'pais': 'pais',
            'country': 'pais',
            'edad': 'edad',
            'age': 'edad',
            'fecha': 'fecha',
            'date': 'fecha',
            'created_at': 'fecha_creacion',
            'updated_at': 'fecha_actualizacion',
            'precio': 'precio',
            'price': 'precio',
            'cantidad': 'cantidad',
            'quantity': 'cantidad',
            'total': 'total',
            'subtotal': 'subtotal',
            'impuesto': 'impuesto',
            'tax': 'impuesto',
            'estado': 'estado',
            'status': 'estado',
        }
        
        for col in self.df.columns:
            col_lower = str(col).lower().strip()
            if col_lower in common_mappings:
                self.mapping[col] = common_mappings[col_lower]
            else:
                self.unmapped_columns.append(col)
                # Usar el nombre original limpio
                clean_name = self._clean_column_name(col)
                self.mapping[col] = clean_name
        
        return self.mapping
    
    def manual_map(self, user_mapping: Dict[str, str]) -> Dict[str, str]:
        """Aplica un mapeo manual definido por el usuario"""
        for original, new in user_mapping.items():
            if original in self.df.columns and new:
                self.mapping[original] = self._clean_column_name(new)
                if original in self.unmapped_columns:
                    self.unmapped_columns.remove(original)
        
        return self.mapping
    
    def apply_mapping(self) -> pd.DataFrame:
        """Aplica el mapeo al DataFrame"""
        if not self.mapping:
            self.auto_map()
        
        # Renombrar columnas
        df_mapped = self.df.rename(columns=self.mapping)
        
        # Eliminar columnas no mapeadas si existen
        # (Esto debería manejarse con cuidado)
        
        return df_mapped
    
    def get_mapping_preview(self) -> Dict[str, Any]:
        """Retorna una vista previa del mapeo"""
        preview = {
            'mapped': [],
            'unmapped': [],
            'suggestions': []
        }
        
        for col in self.df.columns:
            if col in self.mapping:
                preview['mapped'].append({
                    'original': col,
                    'new': self.mapping[col],
                    'sample': self.df[col].head(3).tolist()
                })
            else:
                preview['unmapped'].append({
                    'original': col,
                    'sample': self.df[col].head(3).tolist()
                })
                # Sugerir un nombre
                preview['suggestions'].append({
                    'original': col,
                    'suggested': self._clean_column_name(col)
                })
        
        return preview
    
    def _clean_column_name(self, name: str) -> str:
        """Limpia el nombre de columna"""
        import re
        name = re.sub(r'[^\w\s]', '', str(name))
        name = name.replace(' ', '_')
        name = re.sub(r'_+', '_', name)
        name = name.strip('_')
        if name and name[0].isdigit():
            name = f'col_{name}'
        if not name:
            name = 'columna'
        return name.lower()[:63]
