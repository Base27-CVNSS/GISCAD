"""#5: synthetic DXF roundtrip for entity coverage, separate from build()."""
import ezdxf


def rectangle(x, y, width, height):
    return [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]


def fixture():
    doc = ezdxf.new("R2018")
    doc.units = 4
    model = doc.modelspace()
    for i, pattern in enumerate(("ANSI31", "ANSI32")):
        hatch = model.add_hatch()
        hatch.set_pattern_fill(pattern, scale=0.5)
        hatch.paths.add_polyline_path(rectangle(40*i, 0, 30, 20), is_closed=True, flags=1)
        hatch.paths.add_polyline_path(rectangle(40*i+4, 4, 5, 6), is_closed=True, flags=0)
        hatch.paths.add_polyline_path(rectangle(40*i+14, 4, 5, 6), is_closed=True, flags=0)
    text = model.add_text("倾斜标注", dxfattribs={"rotation": 37, "height": 2.5})
    text.dxf.insert = (2, 40, 0)
    doc.styles.get("Standard").dxf.font = "simfang.ttf"
    model.add_ellipse((35, 35), major_axis=(8, 3), ratio=0.5, start_param=.2, end_param=4.)
    model.add_spline([(0, 30), (8, 35), (16, 30), (25, 37)], degree=3)
    return doc


def mleader_fixture():
    """Separate editable MLEADER candidate; native AutoCAD parity is a test gate."""
    from ezdxf.math import Vec2
    from ezdxf.render import ConnectionSide

    doc = ezdxf.new("R2018", setup=True)
    builder = doc.modelspace().add_multileader_mtext()
    builder.set_content("Leader probe")
    builder.add_leader_line(ConnectionSide.left, [Vec2(0, 0), Vec2(10, 10)])
    builder.build(insert=Vec2(20, 10))
    return doc
