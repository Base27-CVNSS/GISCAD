"""Manifest v2 editable CAD entities with geometry readback."""
import math
from itertools import combinations

from ezdxf.enums import TextEntityAlignment
from ezdxf.lldxf.const import HATCH_STYLE_NESTED
from ezdxf.math import Vec2, intersection_line_line_2d, is_point_in_polygon_2d, is_point_on_line_2d
from ezdxf.render import ConnectionSide, TextAlignment
from ezdxf.tools import pattern

from .manifest import InvalidJob, nonempty, number, point

TYPES = {"ellipse":"ELLIPSE", "spline":"SPLINE", "leader":"LEADER", "pattern_hatch":"HATCH",
         "mleader":"MULTILEADER"}
ALIGN = {k: TextEntityAlignment[k] for k in ("LEFT","CENTER","RIGHT","MIDDLE_CENTER")}
PATTERNS = set(pattern.load()) | {"SOLID"}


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
        start=number(spec.get("start_param",0),"ellipse.start_param")
        end=number(spec.get("end_param",math.tau),"ellipse.end_param")
        if not 0<=start<math.tau or not 0<end<=math.tau or start==end:
            raise InvalidJob("Invalid ellipse parameters in radians")
    elif kind == "spline" and "control_points" in spec:
        pts=[point(p,"spline.control_points") for p in spec["control_points"]]
        degree=spec.get("degree",3)
        if ("points" in spec or type(degree) is not int or not 1<=degree<=3 or len(pts)<=degree or
                type(spec.get("closed",False)) is not bool):
            raise InvalidJob("Invalid explicit spline degree, vertices or closure")
        knots=[number(n,"spline.knots") for n in spec["knots"]]
        if (len(knots)!=len(pts)+degree+1 or knots!=sorted(knots) or knots[degree]>=knots[-degree-1]
                or (spec.get("closed") and math.dist(pts[0],pts[-1])>tolerance)):
            raise InvalidJob("Invalid spline knots or closed endpoints")
    elif kind in {"spline", "leader"}:
        coords = [point(p, kind) for p in spec["points"]]
        if (len(coords) < (4 if kind == "spline" else 2)
                or any(math.dist(a,b) <= tolerance for a,b in zip(coords,coords[1:]))):
            raise InvalidJob(f"Insufficient distinct {kind} vertices")
    elif kind == "mleader":
        point(spec["insert"], "mleader.insert")
        number(spec["height"], "mleader.height", 0)
        number(spec["arrow_size"], "mleader.arrow_size", 0)
        nonempty(spec["text"], "mleader.text (use \\P for line breaks)")
        if spec.get("align", "left") not in {"left", "center", "right"} or not spec["leaders"]:
            raise InvalidJob("MLEADER needs an alignment and at least one leader")
        for branch in spec["leaders"]:
            pts = [point(p,"mleader vertex") for p in branch["points"]]
            if branch["side"] not in {"left","right"} or not pts or any(
                    math.dist(a,b)<=tolerance for a,b in zip(pts,pts[1:])):
                raise InvalidJob("Invalid MLEADER branch")
    else:
        if nonempty(spec["pattern"], "pattern") not in PATTERNS:
            raise InvalidJob("Unknown built-in hatch pattern")
        number(spec.get("scale", 1), "hatch.scale", 0)
        angle = number(spec.get("angle", 0), "hatch.angle")
        if spec["pattern"]=="SOLID" and (angle or "scale" in spec):
            raise InvalidJob("A solid hatch has no angle or scale")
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
def draw(model, spec, attrs, *, unit_mm=1., text_style="Standard", paper_scale=1.):
    kind = spec["type"]
    if kind == "ellipse":
        return model.add_ellipse(spec["center"], spec["major_axis"], spec["ratio"],
                                 start_param=spec.get("start_param",0),end_param=spec.get("end_param",math.tau),
                                 dxfattribs=attrs)
    if kind == "spline":
        if "control_points" in spec:
            entity=model.add_spline(degree=spec.get("degree",3),dxfattribs=attrs)
            entity.control_points=spec["control_points"]
            entity.knots=spec["knots"]
            entity.closed=spec.get("closed",False)
            return entity
        return model.add_spline(fit_points=spec["points"], degree=3, dxfattribs=attrs)
    if kind == "leader":
        return model.add_leader(spec["points"], dimstyle="Standard",
                                override={"dimasz":1.8*paper_scale,"dimtxt":2.5*paper_scale},
                                dxfattribs=attrs)
    if kind == "mleader":
        builder = model.add_multileader_mtext(dxfattribs=attrs)
        builder.set_content(spec["text"], char_height=spec["height"], style=text_style,
                            alignment=TextAlignment[spec.get("align","left")])
        builder.set_arrow_properties(size=spec["arrow_size"])
        builder.set_connection_properties(landing_gap=spec["height"]/2, dogleg_length=spec["height"]*2)
        for branch in spec["leaders"]:
            builder.add_leader_line(ConnectionSide[branch["side"]], Vec2.list(branch["points"]))
        builder.build(Vec2(spec["insert"]))
        return builder.multileader
    hatch = model.add_hatch(dxfattribs=attrs)
    if spec["pattern"]=="SOLID":
        hatch.set_solid_fill(style=HATCH_STYLE_NESTED)
    else:
        hatch.set_pattern_fill(spec["pattern"], scale=spec.get("scale",1)/unit_mm,
                               angle=spec.get("angle",0), style=HATCH_STYLE_NESTED,
                               definition=pattern.load()[spec["pattern"]])
    hatch.dxf.color = 256
    for i, ring in enumerate(spec["rings"]):
        hatch.paths.add_polyline_path(ring, is_closed=True, flags=1 if i == 0 else 0)
    return hatch


def compare(spec, entity, close, *, unit_mm=1., text_style="Standard", paper_scale=1.):
    def vertices(actual, expected):
        return len(actual) == len(expected) and all(close(p,q) for p,q in zip(actual,expected))

    kind = spec["type"]
    if kind == "ellipse":
        valid = (close(entity.dxf.center, spec["center"]) and close(entity.dxf.major_axis, spec["major_axis"])
                 and math.isclose(entity.dxf.ratio, spec["ratio"], abs_tol=1e-9)
                 and math.isclose(entity.dxf.start_param, spec.get("start_param",0), abs_tol=1e-9)
                 and math.isclose(entity.dxf.end_param, spec.get("end_param",math.tau), abs_tol=1e-9))
    elif kind == "spline":
        if "control_points" in spec:
            valid=(entity.dxf.degree==spec.get("degree",3) and entity.closed==spec.get("closed",False)
                   and vertices(entity.control_points,spec["control_points"]) and not len(entity.fit_points)
                   and len(entity.knots)==len(spec["knots"]) and all(
                       math.isclose(a,b,abs_tol=1e-9) for a,b in zip(entity.knots,spec["knots"]))
                   and all(math.isclose(w,1.) for w in entity.weights))
        else:
            valid = entity.dxf.degree==3 and not entity.closed and vertices(entity.fit_points,spec["points"])
    elif kind == "leader":
        valid = (entity.dxf.has_arrowhead==1 and vertices(entity.vertices,spec["points"]) and
                 math.isclose(entity.override().get("dimasz"),1.8*paper_scale,rel_tol=1e-9))
    elif kind == "mleader":
        ctx = entity.context
        actual = [(leader.dogleg_vector.x>0,line.vertices) for leader in ctx.leaders for line in leader.lines]
        pending = list(actual)
        for branch in spec["leaders"]:
            match = next((i for i,(left,pts) in enumerate(pending)
                          if left==(branch["side"]=="left") and vertices(pts,branch["points"])),None)
            if match is None:
                return ["mleader branch topology"]
            pending.pop(match)
        mtext=ctx.mtext
        style=entity.doc.entitydb.get(mtext.style_handle) if mtext else None
        valid = (not pending and mtext is not None and mtext.default_content==spec["text"]
                 and close(mtext.insert,spec["insert"]) and mtext.alignment==TextAlignment[spec.get("align","left")]
                 and style is not None and style.dxftype()=="STYLE" and style.dxf.name==text_style
                 and close(ctx.char_height,spec["height"]) and close(ctx.arrow_head_size,spec["arrow_size"])
                 and close(entity.dxf.arrow_head_size,spec["arrow_size"]) and entity.dxf.leader_type==1
                 and entity.dxf.style_handle==entity.doc.mleader_styles.get("Standard").dxf.handle
                 and not entity.dxf.get("arrow_head_handle"))
    else:
        rings = list(entity.paths)
        solid=spec["pattern"]=="SOLID"
        valid = (entity.dxf.pattern_name == spec["pattern"] and bool(entity.dxf.solid_fill)==solid
                 and len(list(entity.paths.rendering_paths(entity.dxf.hatch_style))) == len(rings)
                 and (solid or (entity.dxf.pattern_double==0
                     and abs((entity.dxf.pattern_angle-spec.get("angle",0)+180)%360-180)<=1e-6
                     and math.isclose(entity.dxf.pattern_scale,spec.get("scale",1)/unit_mm,rel_tol=1e-9)))
                 and len(rings) == len(spec["rings"])
                 and all(getattr(ring, "is_closed", False)
                         and bool(ring.path_type_flags & 1) == (index == 0)
                         and vertices(ring.vertices, pts)
                         and all(abs(v[2]) <= 1e-9 for v in ring.vertices)
                         for index,(ring,pts) in enumerate(zip(rings,spec["rings"]))))
    return [] if valid else [f"{kind} geometry or attributes"]
