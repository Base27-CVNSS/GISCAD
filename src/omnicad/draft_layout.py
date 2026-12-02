"""Plan local annotation edits against the geometry already in a manifest."""
from copy import deepcopy
from functools import lru_cache
import math

from ezdxf import bbox, path
from ezdxf.fonts import fonts
from ezdxf.math import Vec2

from . import dimensions, omnigb, units
from .formal import drawing_text


TEXT_TYPES = {"TEXT", "MTEXT", "ATTRIB"}
OUTLINES = {"LINE", "LWPOLYLINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE"}


@lru_cache(maxsize=32)
def _font_chars(name):
    manager = fonts.font_manager
    if not manager.has_font(name):
        return None
    try:
        face = manager.get_ttf_font(name)
        return frozenset(face.getBestCmap() or ()) if face is not None else None
    except (OSError, KeyError, fonts.FontNotFoundError):
        return None


def font_problem(doc, entity):
    style = doc.styles.get(entity.dxf.style) if entity.dxf.style in doc.styles else None
    name = style.dxf.font if style is not None else ""
    chars = _font_chars(name)
    if chars is None:
        return {"font": name, "reason": "font_not_measurable"}
    missing = sorted({c for c in drawing_text(entity) if not c.isspace() and ord(c) not in chars})
    return {"font": name, "missing_glyphs": missing} if missing else None


def bounds(entities):
    box = bbox.extents(list(entities))
    return (Vec2(box.extmin), Vec2(box.extmax)) if box.has_data else None


def overlaps(a, b, tol):
    return min(a[1].x, b[1].x) - max(a[0].x, b[0].x) > tol and (
        min(a[1].y, b[1].y) - max(a[0].y, b[0].y) > tol)


def inside(box, region, tol):
    return all(lo-tol <= a <= b <= hi+tol for lo, a, b, hi in zip(region[0],box[0],box[1],region[1]))


def segment_hits_box(a, b, box, tol):
    """Clip a line segment against the open interior of a rectangle."""
    enter, leave = 0., 1.
    for start, delta, low, high in zip(a, b-a, box[0], box[1]):
        low += tol
        high -= tol
        if high <= low:
            return False
        if delta == 0:
            if not low < start < high:
                return False
            continue
        first, last = sorted(((low-start)/delta, (high-start)/delta))
        enter, leave = max(enter, first), min(leave, last)
        if leave <= enter:
            return False
    return True


def crosses(a, b, c, d, tol):
    """Detect an interior crossing, excluding intentional shared endpoints."""
    direction, other = b-a, d-c
    if direction.magnitude <= tol or other.magnitude <= tol:
        return False
    denom = direction.det(other)
    if abs(denom) <= tol*max(direction.magnitude, other.magnitude):
        if abs((c-a).det(direction)) > tol*direction.magnitude:
            return False
        unit = direction.normalize()
        x, y = sorted(((c-a).dot(unit), (d-a).dot(unit)))
        return min(y, direction.magnitude)-max(x, 0.) > tol
    t, u = (c-a).det(other)/denom, (c-a).det(direction)/denom
    return 0 < t < 1 and 0 < u < 1


def segments(entity, precision):
    if entity.dxftype() not in OUTLINES:
        return []
    points = list(map(Vec2, path.make_path(entity).flattening(precision, segments=4)))
    return list(zip(points, points[1:]))


def dimension_graphics(entity):
    return [part for part in entity.virtual_entities() if part.dxftype() != "POINT"
            and part.dxf.layer.casefold() != "defpoints"]


def view_region(job):
    from .dxf import sheet_geometry
    if "sheet" not in job:
        return None
    center = Vec2(job["sheet"]["view_center"])
    w, h = sheet_geometry(job["sheet"])[1]
    radius = Vec2(w, h) * (units.viewport_scale(job)/2)
    return center-radius, center+radius


def _line_parts(parts, step):
    return [segment for part in parts for segment in segments(part, step)]


def _label_parts(parts):
    return [part for part in parts if part.dxftype() in TEXT_TYPES]


def features(specs):
    """Expose entity IDs carrying plausible dimension witnesses for review."""
    result = []
    for item in specs:
        kind = item["type"]
        if kind == "line":
            result.append({"id": item["id"], "kinds": ["linear", "aligned"],
                           "witnesses": [item["start"], item["end"]]})
        elif kind in {"circle", "arc"}:
            result.append({"id": item["id"], "kinds": ["radius", "diameter"] if kind == "circle" else ["radius"],
                           "center": item["center"], "radius": item["radius"]})
    return result


def plan(job, doc):
    """Move only opted-in annotation entities, returning a new explicit manifest."""
    from .dxf import FONT_STYLE, indexed

    config = job["drafting"].get("layout", {})
    requested, leaders = set(config.get("dimensions", [])), set(config.get("leaders", []))
    if "sheet" not in job and (requested or leaders):
        raise ValueError("Applying a drafted layout needs a reviewed sheet and scale")
    model = doc.modelspace()
    entities = indexed(model)
    result = deepcopy(job)
    original = {e["id"]: e for e in result["entities"]}
    region = view_region(job)
    tol = units.model_tolerance(job)
    scale = units.viewport_scale(job)
    precision = max(tol, scale*.05)
    pitch = omnigb.style(job)["lane_pitch"]*scale
    max_lanes = config.get("max_lanes", 12)
    obstacles, text_boxes = [], []
    font_findings = []
    for key, entity in entities.items():
        if key in requested | leaders:
            continue
        parts = dimension_graphics(entity) if entity.dxftype() == "DIMENSION" else [entity]
        obstacles.extend(_line_parts(parts, precision))
        for part in _label_parts(parts):
            problem = font_problem(doc, part)
            if problem:
                font_findings.append({"id": key, **problem})
            if block := bounds([part]):
                text_boxes.append(block)
    report = {"features": features(job["entities"]), "changes": [], "unplaced": [],
              "font_findings": font_findings}
    if font_findings:
        report["unplaced"].extend({"id": key, "reason": "annotation_font_unverified"} for key in sorted(requested | leaders))
        return result, report

    for key in sorted(requested, key=lambda k: (original[k]["expected"], k)):
        spec = original[key]
        problems = [problem for part in _label_parts(dimension_graphics(entities[key]))
                    if (problem := font_problem(doc, part))]
        if problems:
            report["font_findings"].extend({"id": key, **problem} for problem in problems)
            report["unplaced"].append({"id": key, "reason": "annotation_font_unverified"})
            continue
        previous = Vec2(spec["base"])
        angle = omnigb.axis(spec)
        normal = Vec2(-math.sin(angle), math.cos(angle))
        a, b = Vec2(spec["start"]), Vec2(spec["end"])
        low, high = sorted((a.dot(normal), b.dot(normal)))
        lanes = [previous]
        for lane in range(max_lanes):
            offset = (lane+1)*pitch
            lanes.extend((previous+normal*(target-previous.dot(normal))
                          for target in (low-offset, high+offset)))
        for base in sorted(lanes, key=lambda candidate: candidate.distance(previous)):
            candidate = spec | {"base": list(base)}
            entity = dimensions.draw(model, candidate, {"layer": spec["layer"]}, job, FONT_STYLE)
            parts = dimension_graphics(entity)
            label = bounds(_label_parts(parts))
            strokes = _line_parts(parts, precision)
            all_bounds = bounds(parts)
            model.delete_entity(entity)
            # Dimension-block LINEs include extension lines. Collisions are tested
            # on the dimension line itself; extension lines touch their witnesses.
            d1, d2 = (p + normal*(base-p).dot(normal) for p in (a,b))
            if (not label or not all_bounds or not inside(all_bounds, region, tol)
                    or any(overlaps(label, box, tol) or segment_hits_box(d1,d2,box,tol) for box in text_boxes)
                    or any(segment_hits_box(c,d,label,tol) or crosses(d1,d2,c,d,tol) for c,d in obstacles)):
                continue
            spec["base"] = list(base)
            obstacles.extend(strokes)
            text_boxes.append(label)
            if base.distance(previous) > tol:
                report["changes"].append({"id": key, "field": "base", "before": list(previous), "after": list(base)})
            break
        else:
            report["unplaced"].append({"id": key, "reason": "no_clear_dimension_lane"})

    for key in sorted(leaders):
        spec = original[key]
        field = "points"
        old = [list(p) for p in spec[field]]
        a, b = Vec2(old[0]), Vec2(old[-1])
        candidates = [old, [a, Vec2(a.x,b.y), b], [a, Vec2(b.x,a.y), b]]
        for lane in range(1, max_lanes+1):
            for offset in (lane*pitch, -lane*pitch):
                y = (a.y+b.y)/2+offset
                x = (a.x+b.x)/2+offset
                candidates.extend(([a, Vec2(a.x,y), Vec2(b.x,y), b],
                                   [a, Vec2(x,a.y), Vec2(x,b.y), b]))
        for points in candidates:
            cads = list(map(Vec2, points))
            edges = list(zip(cads,cads[1:]))
            if any(c.distance(d) <= tol for c,d in edges) or not inside(bounds_points(cads),region,tol):
                continue
            if any(any(crosses(c,d,x,y,tol) for x,y in obstacles) or
                   any(segment_hits_box(c,d,box,tol) for box in text_boxes) for c,d in edges):
                continue
            obstacles.extend(edges)
            spec[field] = list(map(list,cads))
            if spec[field] != old:
                report["changes"].append({"id": key,"field":field,"before":old,"after":spec[field]})
            break
        else:
            report["unplaced"].append({"id": key, "reason": "no_clear_leader_route"})
    return result, report


def bounds_points(points):
    xs, ys = zip(*points)
    return Vec2(min(xs), min(ys)), Vec2(max(xs), max(ys))
