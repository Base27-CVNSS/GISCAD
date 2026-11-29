"""#6: PDF user-space coordinates and review-only two-color SVG overlay."""
from math import hypot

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
    page = PdfReader(path, strict=True).pages[page_number]
    if page.rotation or page.user_unit != 1:
        raise ValueError("Prototype expects unrotated PDF in standard user units")
    matrix = (1, 0, 0, 1, 0, 0)
    stack, painted, pending, text = [], [], [], []
    skipped = set()
    first = current = None

    def close():
        nonlocal current
        if current is not None and first is not None and current != first:
            pending.append(("line", (current, first)))
            current = first

    def require_current():
        if current is None:
            raise ValueError("Path command without a current point")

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
            x, y, w, h = map(float, args)
            corners = [transform(matrix, p) for p in ((x,y), (x+w,y), (x+w,y+h), (x,y+h), (x,y))]
            pending.extend(("line", (p, q)) for p, q in zip(corners, corners[1:]))
            first = current = corners[0]
        elif op == b"h":
            close()
        elif op in (b"S",b"s",b"f",b"F",b"f*",b"B",b"B*",b"b",b"b*",b"n"):
            if op in (b"s", b"b", b"b*"):
                close()
            if op != b"n":
                painted.extend(pending)
            pending.clear()
            first = current = None
        elif op in (b"Do",b"W",b"W*",b"sh",b"INLINE IMAGE"):
            skipped.add(op.decode("ascii"))
    if stack:
        raise ValueError("Unbalanced PDF graphics state")

    def visitor(value, cm, tm, _font, _size):
        if value.strip():
            text.append((value.strip(), transform(compose(cm, tm), (0, 0))))

    page.extract_text(visitor_text=visitor)
    return {"paths": painted, "text": text, "unsupported": sorted(skipped)}


def register(source, target, tolerance):
    """Orientation-preserving similarity from reviewed control pairs."""
    if len(source) != len(target) or len(source) < 2 or tolerance <= 0:
        raise ValueError("Need matched control pairs and positive tolerance")
    p, q = complex(*source[0]), complex(*source[1])
    u, v = complex(*target[0]), complex(*target[1])
    if p == q or u == v:
        raise ValueError("Control baseline is degenerate")
    ratio = (v-u)/(q-p)
    offset = u-ratio*p
    m = (ratio.real, ratio.imag, -ratio.imag, ratio.real, offset.real, offset.imag)
    residual = max(hypot(*(a-b for a,b in zip(transform(m,p),q))) for p,q in zip(source,target))
    if residual > tolerance:
        raise ValueError("Control residual exceeds tolerance")
    return m, residual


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
