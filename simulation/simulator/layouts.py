"""Distribuciones de muestreo; no representan cobertura agronómica calibrada."""
from collections.abc import Mapping
from math import hypot
import numpy as np
from simulator.geometry import Position, POSITIONS, PARCEL_WIDTH_M, PARCEL_HEIGHT_M

LAYOUT_COUNTS = (4, 6, 8, 12)

def node_layout(count=6):
    """Centros de celdas; seis conserva exactamente las coordenadas oficiales."""
    if isinstance(count, bool) or not isinstance(count, int) or count not in LAYOUT_COUNTS:
        raise ValueError("Se admiten distribuciones de 4, 6, 8 o 12 ubicaciones.")
    if count == 6:
        return dict(POSITIONS)
    columns, rows = {4:(2,2),8:(4,2),12:(4,3)}[count]
    return {f"P{k+1}":Position((col+.5)*PARCEL_WIDTH_M/columns,
                               (row+.5)*PARCEL_HEIGHT_M/rows)
            for k,(row,col) in enumerate((r,c) for r in range(rows) for c in range(columns))}

def validate_positions(positions):
    if not isinstance(positions, Mapping) or not positions:
        raise ValueError("Se requiere un mapa no vacío de posiciones.")
    result = dict(positions)
    if len(result)>64:
        raise ValueError("Máximo 64 ubicaciones de evaluación.")
    for name, point in result.items():
        if not isinstance(name,str) or not name.strip() or name=="TOTAL":
            raise ValueError("Identificador de posición inválido.")
        if not isinstance(point,Position):
            raise TypeError("Cada coordenada debe ser Position.")
        if not (0<=point.x_m<=PARCEL_WIDTH_M and 0<=point.y_m<=PARCEL_HEIGHT_M):
            raise ValueError("Las posiciones deben estar dentro de la parcela.")
    if len(set(result.values())) != len(result):
        raise ValueError("No se admiten ubicaciones duplicadas.")
    return result

def spatial_indicators(count):
    """Resolución geométrica: distancia a muestra más cercana, no radio de sensor."""
    positions=node_layout(count)
    points=np.array([(p.x_m,p.y_m) for p in positions.values()])
    separation=np.linalg.norm(points[:,None,:]-points[None,:,:],axis=2)
    np.fill_diagonal(separation,np.inf)
    xx,yy=np.meshgrid(np.linspace(0,PARCEL_WIDTH_M,161),np.linspace(0,PARCEL_HEIGHT_M,101))
    grid=np.column_stack([xx.ravel(),yy.ravel()])
    nearest=np.linalg.norm(grid[:,None,:]-points[None,:,:],axis=2).min(axis=1)
    return dict(node_count=count,area_per_node_m2=PARCEL_WIDTH_M*PARCEL_HEIGHT_M/count,
        nearest_spacing_mean_m=float(separation.min(axis=1).mean()),
        nearest_spacing_min_m=float(separation.min()),
        max_nearest_sample_distance_m=float(nearest.max()),
        events_per_node_day=96,theoretical_events_day=count*96,
        node_hardware_count=count,gateway_hardware_count=1,total_hardware_count=count+1,
        relative_complexity=count/6)
