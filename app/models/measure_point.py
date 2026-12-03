"""Puntos de medición de una actividad (varias lecturas estructuradas en una misma tarea).

Justificación: una actividad tenía una sola lectura (unidad, mínimo y máximo). Medir voltaje en un tablero trifásico
pide L1–L2, L2–L3, L3–L1, cada fase contra neutro y neutro contra tierra; antes había que escribirlos separados por
comas en un solo campo. Cada punto tiene su etiqueta, su rango esperado y, si se quiere, su propia unidad; al
ejecutar se captura un valor por punto y cada uno se compara contra su rango.
"""
from app import db


class ActivityMeasurePoint(db.Model):
    __tablename__ = 'activity_measure_points'

    id = db.Column(db.Integer, primary_key=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id'), nullable=False, index=True)
    label = db.Column(db.String(60), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey('units_of_measure.id'), nullable=True)   # vacío = la de la actividad
    min_value = db.Column(db.Float)
    max_value = db.Column(db.Float)
    position = db.Column(db.Integer, nullable=False, default=0)

    unit = db.relationship('UnitOfMeasure')

    def out_of_range(self, value):
        try:
            v = float(str(value).replace(',', '.'))
        except (TypeError, ValueError):
            return False
        return (self.min_value is not None and v < self.min_value) or (self.max_value is not None and v > self.max_value)


# Configuraciones frecuentes: nombre → puntos. Eléctricas por tipo de conexión; otras de varias variables.
PRESETS = {
    'Monofásico (fase, neutro y tierra)': ['L–N', 'L–T', 'N–T'],
    'Bifásico (dos fases con neutro)': ['L1–L2', 'L1–N', 'L2–N', 'N–T'],
    'Trifásico estrella con neutro': ['L1–L2', 'L2–L3', 'L3–L1', 'L1–N', 'L2–N', 'L3–N', 'N–T'],
    'Trifásico delta (sin neutro)': ['L1–L2', 'L2–L3', 'L3–L1', 'L1–T', 'L2–T', 'L3–T'],
    'Corriente por fase (trifásico)': ['L1', 'L2', 'L3'],
    'Vibración (tres ejes)': ['Horizontal', 'Vertical', 'Axial'],
    'Presión entrada y salida': ['Entrada', 'Salida'],
    'Temperatura por zona (4 zonas)': ['Zona 1', 'Zona 2', 'Zona 3', 'Zona 4'],
    'Aislamiento de motor (megger)': ['U–T', 'V–T', 'W–T', 'U–V', 'V–W', 'W–U'],
}
