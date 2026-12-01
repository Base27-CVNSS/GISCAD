"""Manifest v2 editable CAD entities with geometry readback."""
import math
from itertools import combinations

from ezdxf.enums import TextEntityAlignment
from ezdxf.lldxf.const import HATCH_STYLE_NESTED
from ezdxf.math import Vec2, intersection_line_line_2d, is_point_in_polygon_2d, is_point_on_line_2d

from .manifest import InvalidJob, nonempty, number, point

TYPES = {"ellipse":"ELLIPSE", "spline":"SPLINE", "leader":"LEADER", "pattern_hatch":"HATCH"}
ALIGN = {k: TextEntityAlignment[k] for k in ("LEFT","CENTER","RIGHT","MIDDLE_CENTER")}
PATTERNS = {"ANSI31", "ANSI32", "ANSI33", "ANSI34", "ANSI35", "ANSI36", "ANSI37", "ANSI38"}


def intersect(a,b,tolerance):
    return (intersection_line_line_2d(a,b,virtual=False,abs_tol=tolerance) is not None
            or any(is_point_on_line_2d(p,*b,ray=False,abs_tol=tolerance) for p in a)
            or any(is_point_on_line_2d(p,*a,ray=False,abs_tol=tolerance) for p in b))


def validate_text(spec):
    number(spec.get("rotation", 0), "text.rotation")
    if abs(number(spec.get("oblique", 0), "text.oblique")) > 85:
        raise InvalidJob("Text oblique angle must be within ±85°")
    if spec.get("align", "LEFT") not in ALIGN:
        raise InvalidJob("Unsupported TEXT alignment")


def validate(spec, tolerance):
    kind = spec["type"]
    if kind == "ellipse":
        point(spec["center"], "ellipse.center")
        axis = point(spec["major_axis"], "ellipse.major_axis")
        ratio = number(spec["ratio"], "ellipse.ratio", 0)
        if math.hypot(*axis) * ratio <= tolerance or ratio > 1:
            raise InvalidJob("Ellipse axes must be positive, with minor <= major")
    elif kind in {"spline", "leader"}:
        coords = [point(p, kind) for p in spec["points"]]
        if (len(coords) < (4 if kind == "spline" else 2)
                or any(math.dist(a,b) <= tolerance for a,b in zip(coords,coords[1:]))):
            raise InvalidJob(f"Insufficient distinct {kind} vertices")
    else:
        if nonempty(spec["pattern"], "pattern") not in PATTERNS:
            raise InvalidJob("Use one of the supported ANSI hatch patterns")
        number(spec.get("scale", 1), "hatch.scale", 0)
        rings = [[point(p, "hatch.ring") for p in ring] for ring in spec["rings"]]
        if not rings:
            raise InvalidJob("Hatch requires an exterior ring")
        for ring in rings:
            edges = list(zip(ring, ring[1:]+ring[:1]))
            if (len(ring) < 3 or any(math.dist(a,b) <= tolerance for a,b in edges)
                    or abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in edges)) <= tolerance**2):
                raise InvalidJob("Invalid hatch ring")
        polygons = [Vec2.list(ring) for ring in rings]
        segments = [list(zip(ring,ring[1:]+ring[:1])) for ring in polygons]
        for sides in segments:
            for (i,a),(j,b) in combinations(enumerate(sides),2):
                if j-i not in (1,len(sides)-1) and intersect(a,b,tolerance):
                    raise InvalidJob("Hatch self-intersection")
        if any(is_point_in_polygon_2d(p,polygons[0],abs_tol=tolerance) != 1 for ring in polygons[1:] for p in ring):
            raise InvalidJob("Hatch islands must be inside the exterior")
        if any(intersect(a,b,tolerance) for x,y in combinations(segments,2) for a in x for b in y):
            raise InvalidJob("Hatch rings intersect or touch")
        if any(is_point_in_polygon_2d(a[0],b)==1 or is_point_in_polygon_2d(b[0],a)==1
               for a,b in combinations(polygons[1:],2)):
            raise InvalidJob("Hatch islands cannot be nested")


def draw(model, spec, attrs):
    kind = spec["type"]
    if kind == "ellipse":
        return model.add_ellipse(spec["center"], spec["major_axis"], spec["ratio"], dxfattribs=attrs)
    if kind == "spline":
        return model.add_spline(fit_points=spec["points"], degree=3, dxfattribs=attrs)
    if kind == "leader":
        return model.add_leader(spec["points"], dxfattribs=attrs)
    hatch = model.add_hatch(dxfattribs=attrs)
    hatch.set_pattern_fill(spec["pattern"], scale=spec.get("scale", 1), style=HATCH_STYLE_NESTED)
    hatch.dxf.color = 256
    for i, ring in enumerate(spec["rings"]):
        hatch.paths.add_polyline_path(ring, is_closed=True, flags=1 if i == 0 else 0)
    return hatch


def compare(spec, entity, close):
    def vertices(actual, expected):
        return len(actual) == len(expected) and all(close(p,q) for p,q in zip(actual,expected))

    kind = spec["type"]
    if kind == "ellipse":
        valid = (close(entity.dxf.center, spec["center"]) and close(entity.dxf.major_axis, spec["major_axis"])
                 and math.isclose(entity.dxf.ratio, spec["ratio"], abs_tol=1e-9)
                 and math.isclose(entity.dxf.start_param, 0., abs_tol=1e-9)
                 and math.isclose(entity.dxf.end_param, math.tau, abs_tol=1e-9))
    elif kind == "spline":
        valid = entity.dxf.degree == 3 and vertices(entity.fit_points, spec["points"])
    elif kind == "leader":
        valid = entity.dxf.has_arrowhead == 1 and vertices(entity.vertices, spec["points"])
    else:
        rings = list(entity.paths)
        valid = (entity.dxf.pattern_name == spec["pattern"] and entity.dxf.solid_fill == 0
                 and len(list(entity.paths.rendering_paths(entity.dxf.hatch_style))) == len(rings)
                 and entity.dxf.pattern_double == 0
                 and abs((entity.dxf.pattern_angle+180)%360-180)<=1e-6
                 and math.isclose(entity.dxf.pattern_scale, spec.get("scale", 1), abs_tol=1e-9)
                 and len(rings) == len(spec["rings"])
                 and all(getattr(ring, "is_closed", False)
                         and bool(ring.path_type_flags & 1) == (index == 0)
                         and vertices(ring.vertices, pts)
                         and all(abs(v[2]) <= 1e-9 for v in ring.vertices)
                         for index,(ring,pts) in enumerate(zip(rings,spec["rings"]))))
    return [] if valid else [f"{kind} geometry or attributes"]
