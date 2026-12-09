# CAD ↔ GIS interoperability contract (v0.1)

The existing OmniCAD fork is a DXF-focused Python CAD automation library, **not** a DGN V8 engine.
This module adds a separate, explicitly constrained cadastral data-validation and GDAL exchange layer.

## Architecture

DGN V7 / DGN V8 / DXF / Shapefile / KMZ / RTK → format adapter → canonical
parcel FeatureCollection (polygon + stable parcel_id + CRS + metre unit + metadata)
→ geometry/topology validation → GeoPackage / GeoJSON / QGIS / ArcGIS Pro / WebGIS.
For CAD re-export, use approved adapters and compare each geometry and attribute after reopening.

- **GeoPackage** is preferred for QGIS/ArcGIS exchange (CRS, UTF-8 field names and layers).
- **GeoJSON** is a readable bridge for browser tools; use explicit project-level metadata.
  GeoJSON consumers generally expect RFC 7946 WGS84 coordinates, so *do not* send local
  projected coordinates to generic WebGIS without reprojecting to EPSG:4326.
- **DGN V7**: GDAL DGN driver can read and write with limitations.
- **DGN V8**: driver availability depends on GDAL built against ODA SDK; not guaranteed in
  stock GDAL, on GitHub Pages, or in browsers.
- CAD graphics, texts, complex cells, B-splines, 3D objects and references are **not**
  guaranteed round-trip through a GIS polygon representation.
- A DXF / DGN file is not a substitute for official cadastral registry attributes.
- **Area in square metres requires a verified projected CRS with metre units.**
  Record VN-2000 projection zone, central meridian, axis order, coordinate epoch if known.
  An EPSG example is not a substitute for a file's authoritative CRS.

## Data contract

```json
{
  "type": "FeatureCollection",
  "cadgis": {"crs": "EPSG:<verified-code>", "linear_unit": "metre"},
  "features": [{
    "type": "Feature",
    "properties": {"parcel_id": "101", "sheet_no": "12", "area_m2": 100},
    "geometry": {"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]]]}
  }]
}
```

The example's coordinates are *synthetic*, not real cadastral coordinates.
`validate_parcels` checks closure, positive computed area, unique identifiers,
and supplied area within 0.01 m²; it is **not** a substitute for complete GEOS
topology validation (self-intersections, overlap, slivers, precision grids).
The printed report requires human approval and jurisdiction-specific official templates.

## Required acceptance gates

| Workflow | Required checks |
| --- | --- |
| Trích lục / trích đo | Choose the receiving agency's approved template; compare vertex count and coordinate table (including ring closure conventions), measure and signoff. |
| Tách thửa / hợp thửa | Check shared boundary, polygon validity, minimum area and local regulations; before/after area conservation under documented tolerance; preserve source lineage. |
| Thuộc tính | Stable parcel ID; checked sheet/parcel numbers, metadata changes, revision audit and map re-open. |
| In / PDF | Paper A3/A4, selected page scale, viewport, legends/north arrow; compare preview vs final PDF; duplex controlled by printer, not PDF. |
| Vẽ / sửa | Snap with appropriate tolerance, topology, valid closed rings, overlap/gap checks before numbering. |
| RTK / KMZ / Shapefile | Explicit coordinate order and CRS; KMZ is normally geographic WGS84; re-open export in QGIS or ArcGIS Pro and check geometry and attributes. |
| DGN V7/V8 | Check driver, level mappings, UOR and 2D/3D, models, cells, fonts, references; re-open native source and exported file to verify no unsupported entities were silently discarded. |

## Python usage

```python
from omnicad.cadgis import audit_file, convert_with_ogr
print(audit_file("parcels.geojson"))
convert_with_ogr("survey.shp", "survey.gpkg", source_crs="EPSG:<verified-code>")
# DGN V8 only when ODA-enabled driver is truly installed.
```

Before conversion, run `ogrinfo --formats`. For DGN read-only GIS publishing use
`ogr2ogr -f GPKG output.gpkg input.dgn -a_srs ...` only when the correct SRS
is independently established. This preliminary module does not convert KMZ, RTK,
or generate official print templates.
