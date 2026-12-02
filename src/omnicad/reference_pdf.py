"""Review-only PDF comparison in unrotated page coordinates."""
from collections import defaultdict, deque
from itertools import product
from math import floor, hypot, isfinite

from pypdf import PdfReader


def compose(a, b):
    """Return affine matrix that applies b, then a."""
    return (a[0]*b[0]+a[2]*b[1], a[1]*b[0]+a[3]*b[1],
            a[0]*b[2]+a[2]*b[3], a[1]*b[2]+a[3]*b[3],
            a[0]*b[4]+a[2]*b[5]+a[4], a[1]*b[4]+a[3]*b[5]+a[5])


def transform(m, p):
    x, y = map(float, p)
    return (m[0]*x+m[2]*y+m[4], m[1]*x+m[3]*y+m[5])


def extract(path, page_number=0):
    document = PdfReader(path, strict=True)
    if document.is_encrypted:
        raise ValueError("Encrypted PDF requires an authorized decrypted copy")
    if not 0 <= page_number < len(document.pages):
        raise ValueError("PDF page number exceeds the document")
    page = document.pages[page_number]
    if page.rotation or page.user_unit != 1:
        raise ValueError("Prototype expects unrotated PDF in standard user units")
    matrix = (1, 0, 0, 1, 0, 0)
    stack, painted, pending, text = [], [], [], []
    open_subpaths = []
    skipped = set()
    image = False
    first = current = None

    def close():
        nonlocal current
        if current is not None and first is not None and current != first:
            pending.append(("line", (current, first)))
            current = first

    def require_current():
        if current is None:
            raise ValueError("Path command without a current point")

    def record_open_subpath():
        if current is not None and first is not None and current != first:
            open_subpaths.append(("line", (current, first)))

    contents = page.get_contents()
    for args, op in contents.operations if contents is not None else ():
        if op == b"q":
            stack.append(matrix)
        elif op == b"Q":
            if not stack:
                raise ValueError("Invalid PDF graphics state stack")
            matrix = stack.pop()
        elif op == b"cm":
            matrix = compose(matrix, tuple(map(float, args)))
        elif op == b"m":
            record_open_subpath()
            first = current = transform(matrix, args)
        elif op == b"l":
            require_current()
            end = transform(matrix, args)
            pending.append(("line", (current, end)))
            current = end
        elif op in (b"c", b"v", b"y"):
            require_current()
            points = [transform(matrix, args[i:i+2]) for i in range(0, len(args), 2)]
            if op == b"v":
                points.insert(0, current)
            if op == b"y":
                points.insert(1, points[1])
            pending.append(("curve", (current, *points)))
            current = points[-1]
        elif op == b"re":
            record_open_subpath()
            x, y, w, h = map(float, args)
            corners = [transform(matrix, p) for p in ((x,y), (x+w,y), (x+w,y+h), (x,y+h), (x,y))]
            pending.extend(("line", (p, q)) for p, q in zip(corners, corners[1:]))
            first = current = corners[0]
        elif op == b"h":
            close()
        elif op in (b"S",b"s",b"f",b"F",b"f*",b"B",b"B*",b"b",b"b*",b"n"):
            if op == b"s":
                close()
            if op in (b"f",b"F",b"f*",b"B",b"B*",b"b",b"b*"):
                record_open_subpath()
                pending.extend(open_subpaths)
            if op != b"n":
                painted.extend(pending)
            pending.clear()
            open_subpaths.clear()
            first = current = None
        elif op == b"Do":
            xobjects = page.get("/Resources", {}).get_object() if page.get("/Resources") else {}
            table = xobjects.get("/XObject")
            object_ = table.get_object().get(args[0]) if table else None
            if object_ is not None and object_.get_object().get("/Subtype") == "/Image":
                image = True
                skipped.add("raster_image")
            else:
                skipped.add("unparsed_xobject")
        elif op in (b"W",b"W*",b"sh",b"INLINE IMAGE",b"BDC"):
            image |= op == b"INLINE IMAGE"
            skipped.add(op.decode("ascii"))
    if stack:
        raise ValueError("Unbalanced PDF graphics state")

    def visitor(value, cm, tm, _font, _size):
        if value.strip():
            text.append((value.strip(), transform(compose(cm, tm), (0, 0))))

    page.extract_text(visitor_text=visitor)
    category = ("mixed" if painted or text else "scanned") if image else (
        "unknown" if "unparsed_xobject" in skipped or not (painted or text) else "vector")
    return {"paths": painted, "text": text, "unsupported": sorted(skipped),
            "classification": category, "coordinate_unit": "pdf_point"}


def register(source, target, tolerance, method="similarity"):
    """Use two (similarity) or three (affine) fit points plus clean holdouts."""
    if method not in {"similarity", "affine"}:
        raise ValueError("Expected similarity or affine registration")
    required = 3 if method == "similarity" else 4
    if (len(source) != len(target) or len(source) < required or not isfinite(tolerance) or tolerance <= 0
            or any(len(p)!=2 or not all(isfinite(c) for c in p) for p in (*source,*target))):
        raise ValueError("Need finite matched controls, an independent holdout and positive tolerance")
    def basis(points):
        origin = complex(*points[0])
        a,b = (complex(*p)-origin for p in points[1:3])
        area = a.real*b.imag-a.imag*b.real
        if abs(area) <= 1e-6 * max(abs(a), abs(b))**2:
            raise ValueError("Control distribution is degenerate or nearly collinear")
        return origin,a,b,area
    p,a,b,area = basis(source)
    q,c,d,_ = basis(target)
    if method == "similarity":
        ratio=(c/a)
        coefficients=(ratio.real, ratio.imag, -ratio.imag, ratio.real)
    else:
        coefficients=((c.real*b.imag-d.real*a.imag)/area, (c.imag*b.imag-d.imag*a.imag)/area,
                      (d.real*a.real-c.real*b.real)/area, (d.imag*a.real-c.imag*b.real)/area)
        for points, origin, first, second in ((source,p,a,b), (target,q,c,d)):
            holdout = [complex(*v)-origin for v in points[3:]]
            if not any(min(abs(v), abs(v-first), abs(v-second))>1e-6*max(abs(first),abs(second))
                       for v in holdout):
                raise ValueError("Affine registration needs a separate holdout")
    x,y = transform((*coefficients,0,0), (p.real,p.imag))
    m = (*coefficients,q.real-x,q.imag-y)
    residual = max(hypot(*(a-b for a,b in zip(transform(m,p),q))) for p,q in zip(source,target))
    if residual > tolerance:
        raise ValueError("Control residual exceeds tolerance")
    return m, residual


def differences(reference, generated, mapping, tolerance):
    """Consume matched vector/text records once, preserving duplicate evidence."""
    def match(left, right):
        def cell(point):
            return tuple(floor(value/tolerance) for value in point)
        cells = defaultdict(deque)
        for index,(kind,coords) in enumerate(right):
            cells[(kind,*cell(coords[0]))].append(index)
        missing, offsets, used = [], [], set()
        for kind,coords in left:
            x,y = cell(coords[0])
            found = None
            for i,j in product((-1,0,1), repeat=2):
                entries = cells.get((kind,x+i,y+j), ())
                for index in entries:
                    if index in used:
                        continue
                    compare = right[index][1]
                    shift = max(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(coords,compare))
                    if shift <= tolerance and (found is None or (shift,index)<found):
                        found = (shift,index)
            if found is None:
                missing.append((kind,coords))
            else:
                offsets.append(found[0])
                used.add(found[1])
        return {"missing":missing, "extra":[item for i,item in enumerate(right) if i not in used],
                "matched":len(used), "max_matched_shift_pt":max(offsets,default=None)}
    def geometry(data, matrix):
        for kind, points in data["paths"]:
            coords = tuple(transform(matrix,p) for p in points)
            yield kind, min(coords, coords[::-1])
    ident=(1,0,0,1,0,0)
    return {"geometry":match(list(geometry(reference,mapping)),list(geometry(generated,ident))),
            "text":match([(s,(transform(mapping,p),)) for s,p in reference["text"]],
                         [(s,(p,)) for s,p in generated["text"]])}


def overlay_png(reference, generated, mapping, path, region=None):
    from PIL import Image, ImageDraw
    aligned = [(kind, tuple(transform(mapping,p) for p in coords)) for kind,coords in reference]
    points = [p for _,coords in (*aligned,*generated) for p in coords]
    if not points:
        raise ValueError("Overlay needs vector paths")
    xs,ys = zip(*points)
    left,bottom,right,top = region or (min(xs)-1,min(ys)-1,max(xs)+1,max(ys)+1)
    if not (all(isfinite(x) for x in (left,bottom,right,top)) and right>left and top>bottom):
        raise ValueError("Invalid crop region")
    scale=1400/max(right-left,top-bottom)
    image=Image.new("RGB", (max(1,round((right-left)*scale)),max(1,round((top-bottom)*scale))),"white")
    drawing=ImageDraw.Draw(image)
    for geometry,color in ((aligned,"#cc281d"),(generated,"#1655b4")):
        for kind,coords in geometry:
            if kind=="curve":
                seq=[]
                for i in range(17):
                    t=i/16
                    weights=((1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3)
                    seq.append(tuple(sum(p[axis]*w for p,w in zip(coords,weights)) for axis in range(2)))
            else:
                seq=coords
            drawing.line([((x-left)*scale,(top-y)*scale) for x,y in seq], fill=color, width=2)
    with path.open("xb") as stream:
        image.save(stream, format="PNG")


def overlay(reference, generated, mapping):
    groups = []
    for paths, color, matrix in ((reference, "#cc281d", mapping), (generated, "#1655b4", (1,0,0,1,0,0))):
        commands = []
        for shape, points in paths:
            mapped = [transform(matrix, p) for p in points]
            coords = [f"{x:.6f},{-y:.6f}" for x,y in mapped]
            commands.append(f'M {coords[0]} {"C" if shape=="curve" else "L"} {" ".join(coords[1:])}')
        groups.append(f'<path fill="none" stroke="{color}" d="{" ".join(commands)}"/>')
    all_points = [transform(m,p) for paths,m in ((reference,mapping), (generated,(1,0,0,1,0,0)))
                  for _,points in paths for p in points]
    if not all_points:
        raise ValueError("Overlay needs vector paths")
    xs, ys = zip(*all_points)
    box = f"{min(xs)-1} {-max(ys)-1} {max(xs)-min(xs)+2} {max(ys)-min(ys)+2}"
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}">{"".join(groups)}</svg>'
