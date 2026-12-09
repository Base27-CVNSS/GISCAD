import json
import tempfile
import unittest
from pathlib import Path

from omnicad.cadgis import polygon_area, validate_parcels, validate_area_balance, audit_file


class CadGisTests(unittest.TestCase):
    def setUp(self):
        self.data = {"type": "FeatureCollection",
                     "cadgis": {"crs": "EPSG:3405", "linear_unit": "metre"},
                     "features": [{"type": "Feature", "properties": {"parcel_id": "101", "area_m2": 100},
                                   "geometry": {"type": "Polygon", "coordinates": [
                                       [[0,0],[10,0],[10,10],[0,10],[0,0]]]}}]}

    def test_area_and_vertex_count(self):
        self.assertEqual(validate_parcels(self.data)[0]["vertices"], 4)
        self.assertEqual(polygon_area(self.data["features"][0]["geometry"]["coordinates"]), 100)

    def test_area_mismatch(self):
        self.data["features"][0]["properties"]["area_m2"] = 105
        with self.assertRaisesRegex(ValueError, "Area mismatch"):
            validate_parcels(self.data)

    def test_no_unknown_crs(self):
        self.data["cadgis"]["crs"] = ""
        with self.assertRaises(ValueError):
            validate_parcels(self.data)

    def test_area_conservation(self):
        self.assertAlmostEqual(validate_area_balance([100], [60,40])["delta_m2"], 0)
        with self.assertRaises(ValueError):
            validate_area_balance([100], [95])

    def test_round_trip_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "parcels.geojson"
            p.write_text(json.dumps(self.data), encoding="utf-8")
            self.assertEqual(audit_file(p)[0]["parcel_id"], "101")


if __name__ == "__main__":
    unittest.main()
