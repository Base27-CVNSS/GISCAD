"""Native dimension construction and readback for manifest v2."""
import math

from ezdxf.math import Vec2

from . import omnigb, units
from .manifest import InvalidJob, number, point


NEW = omnigb.DIMENSIONS - {"linear_dimension"}
BASE_LENGTHS = {"dimtxt": 2.5, "dimasz": 1.8}
EXTRA_LENGTHS = {"dimexo": .625, "dimexe": 1.25, "dimgap": .625}


def validate(spec, tol):
    key, kind = spec["id"], spec["type"]
    number(spec["expected"], f"{key}.expected", 0)
    if kind in ("aligned_dimension", "angular_dimension"):
        a, b = (point(spec[k], key) for k in ("start", "end"))
        base = point(spec["base"], key)
        if math.dist(a, b) <= tol:
            raise InvalidJob(f"{key}: coincident dimension witnesses")
        if kind == "aligned_dimension":
            return
        center = point(spec["center"], key)
        if any(math.dist(center, item) <= tol for item in (a, b, base)):
            raise InvalidJob(f"{key}: coincident angular vertex and witness")
        first, second, location = ((Vec2(p) - Vec2(center)).angle_deg for p in (a, b, base))
        sweep = (second - first) % 360
        if not 0 < (location - first) % 360 < sweep < 180:
            raise InvalidJob(f"{key}: use a non-reflex angle and place the arc between its rays")
    else:
        point(spec["center"], key)
        number(spec["radius"], key, 0)
        number(spec["angle"], key)


def options(job, kind):
    scale = units.viewport_scale(job)
    lengths = BASE_LENGTHS
    if job["units"] != "mm" or "drafting" in job or kind in NEW:
        lengths = lengths | EXTRA_LENGTHS
    style = omnigb.style(job) if "drafting" in job else {}
    override = {key: style.get(key, value)*scale for key, value in lengths.items()}
    override.update(dimdec=style.get("dimdec", 4 if job["version"] == 2 else 2), dimdsep=46, dimzin=8)
    if kind == "angular_dimension":
        override.update(dimadec=override["dimdec"], dimaunit=0)
    elif job["version"] == 2:
        override["dimlfac"] = units.dimension_factor(job)
    if kind in omnigb.LINEAR and job.get("sheet", {}).get("architectural_ticks", False):
        override["dimblk"] = "ARCHTICK"
    return override


def draw(space, spec, attrs, job, text_style):
    kind = spec["type"]
    override = options(job, kind) | {"dimtxsty": text_style}
    if "display" in spec:
        override["dimpost"] = spec["display"]
    options_ = {"override": override, "dxfattribs": attrs}
    if kind in omnigb.LINEAR:
        angle = math.degrees(omnigb.axis(spec)) if kind == "aligned_dimension" else spec.get("angle", 0)
        dim = space.add_linear_dim(base=spec["base"], p1=spec["start"], p2=spec["end"],
                                   angle=angle, **options_)
        if kind == "aligned_dimension":
            dim.dimension.dxf.dimtype = (dim.dimension.dxf.dimtype & ~15) | 1
    elif kind == "angular_dimension":
        dim = space.add_angular_dim_3p(spec["base"], spec["center"], spec["start"], spec["end"], **options_)
    else:
        add = space.add_radius_dim if kind == "radius_dimension" else space.add_diameter_dim
        dim = add(spec["center"], radius=spec["radius"], angle=spec["angle"], **options_)
    dim.render()
    return dim.dimension


def geometry_errors(spec, entity, tol):
    kind = spec["type"]
    applicable = {"linear_dimension": 0, "aligned_dimension": 1, "angular_dimension": 5,
                  "radius_dimension": 4, "diameter_dimension": 3}
    if entity.dimtype != applicable[kind]:
        return ["native dimension type"]
    angle = omnigb.axis(spec)
    normal = Vec2(-math.sin(angle), math.cos(angle))
    errors = []
    if kind in omnigb.LINEAR:
        witnesses = (entity.dxf.defpoint2, entity.dxf.defpoint3)
        if abs((Vec2(entity.dxf.defpoint) - Vec2(spec["base"])).dot(normal)) > tol:
            errors.append("dimension line placement")
        if kind == "linear_dimension" and abs((entity.dxf.angle-math.degrees(angle)+180) % 360-180) > 1e-6:
            errors.append("dimension angle")
    elif kind == "angular_dimension":
        witnesses = (entity.dxf.defpoint2, entity.dxf.defpoint3)
        center = entity.dxf.defpoint4
        origin = Vec2(center)
        if origin.distance(Vec2(spec["center"])) > tol or abs(
            origin.distance(Vec2(entity.dxf.defpoint)) - origin.distance(Vec2(spec["base"]))
        ) > tol:
            errors.append("angular vertex or arc position")
    else:
        witnesses = ()
        a, b = Vec2(entity.dxf.defpoint), Vec2(entity.dxf.defpoint4)
        radial = Vec2.from_deg_angle(spec["angle"], spec["radius"])
        origin = Vec2(spec["center"])
        expected = (origin, origin+radial) if kind == "radius_dimension" else (origin+radial, origin-radial)
        if max(a.distance(expected[0]), b.distance(expected[1])) > tol:
            errors.append("radial center, radius or direction")
    if any(Vec2(actual).distance(Vec2(spec[key])) > tol or abs(actual.z) > tol
           for actual, key in zip(witnesses, ("start", "end"))):
        errors.append("dimension witnesses")
    measured = entity.get_measurement()
    measurement_tol = 1e-6 if kind == "angular_dimension" else tol
    if abs(measured-spec["expected"]) > measurement_tol or entity.dxf.text not in ("", "<>"):
        errors.append("dimension measurement or override")
    return errors


def style_errors(spec, entity, job):
    kind = spec["type"]
    style = entity.override()
    expected = options(job, kind)
    watched = ("dimlfac", "dimtxt", "dimasz", "dimexo", "dimexe", "dimgap", "dimdec",
               "dimadec", "dimaunit", "dimblk")
    return [key for key in watched if key in expected and (
        (style.get(key) != expected[key]) if isinstance(expected[key], str)
        else not math.isclose(style.get(key, 0), expected[key], abs_tol=1e-10, rel_tol=1e-8)
    )]
