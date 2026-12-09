"""Interoperable CAD/GIS parcel exchange. Optional GDAL/OGR bridge.

No hidden assumption that DGN or geographic coordinates use metres.
Use projected CRS with metre units for legal parcel area workflows.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path


def signed_area(ring):
    if len(ring) < 4 or ring[0][:2] != ring[-1][:2]:
        raise ValueError("Polygon ring must be closed with >= 3 distinct vertices")
    a = sum(float(p[0])*float(q[1])-float(q[0])*float(p[1])
            for p, q in zip(ring, ring[1:])) / 2
    if not math.isfinite(a):
        raise ValueError("Invalid coordinates")
    return a


def polygon_area(coordinates):
    if not coordinates:
        raise ValueError("Empty polygon")
    outer = abs(signed_area(coordinates[0]))
    holes = sum(abs(signed_area(r)) for r in coordinates[1:])
    area = outer - holes
    if area <= 0:
        raise ValueError("Invalid or zero-area parcel")
    return area


def validate_parcels(feature_collection, *, area_tolerance=0.01):
    if feature_collection.get("type") != "FeatureCollection":
        raise ValueError("Expected GeoJSON FeatureCollection")
    metadata = feature_collection.get("cadgis", {})
    if metadata.get("linear_unit") != "metre" or not metadata.get("crs"):
        raise ValueError("cadgis.crs and cadgis.linear_unit='metre' required")
    result = []
    seen = set()
    for feature in feature_collection.get("features", []):
        g = feature.get("geometry") or {}
        if g.get("type") != "Polygon":
            raise ValueError("Only Polygon parcels are supported")
        props = feature.get("properties") or {}
        parcel_id = str(props.get("parcel_id") or "").strip()
        if not parcel_id or parcel_id in seen:
            raise ValueError("Missing/duplicate parcel_id")
        seen.add(parcel_id)
        rings = g["coordinates"]
        computed = polygon_area(rings)
        expected = props.get("area_m2")
        if expected is not None and abs(float(expected)-computed) > area_tolerance:
            raise ValueError(f"Area mismatch: {parcel_id}")
        result.append({"parcel_id": parcel_id, "vertices": len(rings[0])-1,
                       "area_m2": round(computed, 4), "review": "required"})
    return result


def validate_area_balance(before, after, *, absolute_tolerance=0.01):
    b, a = sum(before), sum(after)
    if abs(b-a) > absolute_tolerance:
        raise ValueError(f"Area not conserved: {b} vs {a}")
    return {"before_m2": b, "after_m2": a, "delta_m2": a-b}


def ogr_drivers():
    if not shutil.which("ogrinfo"):
        return {}
    p = subprocess.run(["ogrinfo", "--formats"], capture_output=True, text=True, check=True)
    return {name: line.strip() for line in p.stdout.splitlines()
            for name in ("DGN", "DGNv8", "GPKG", "ESRI Shapefile", "GeoJSON")
            if line.lstrip().startswith(name + " ") or line.lstrip().startswith(name + " -")}


def convert_with_ogr(source, destination, *, source_crs=None, target_crs=None):
    """Convert with installed GDAL; never fabricate source SRS or imply lossless CAD export."""
    if not shutil.which("ogr2ogr"):
        raise RuntimeError("ogr2ogr unavailable; install GDAL separately")
    src, dst = Path(source), Path(destination)
    if not src.is_file():
        raise FileNotFoundError(src)
    formats = {".gpkg": "GPKG", ".geojson": "GeoJSON", ".json": "GeoJSON",
               ".shp": "ESRI Shapefile", ".dgn": "DGN"}
    if dst.suffix.lower() not in formats:
        raise ValueError("Unsupported target extension")
    if src.suffix.lower() == ".dgn":
        drivers = ogr_drivers()
        if not any(k in drivers for k in ("DGN", "DGNv8")):
            raise RuntimeError("No installed DGN driver; V8 requires ODA-enabled GDAL")
    if src.suffix.lower() in (".shp", ".dgn") and not source_crs:
        raise ValueError("Explicit source_crs required for spatially referenced exchange")
    args = ["ogr2ogr", "-f", formats[dst.suffix.lower()], str(dst), str(src)]
    if source_crs:
        args += ["-s_srs", source_crs]
    if target_crs:
        args += ["-t_srs", target_crs]
    subprocess.run(args, capture_output=True, text=True, check=True)
    return dst


def audit_file(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_parcels(data)
