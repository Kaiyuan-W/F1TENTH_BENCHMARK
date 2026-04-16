import re
from pathlib import Path

import omni.usd
from pxr import Gf, Sdf, UsdGeom, Vt


# ==== user config ====
SVG_PATH = Path(r"e:\F1\PhysicBenchmark\usda\Factory_track_from_SM_SD_01_02.svg")
CURVE_PRIM_PATH = "/Root/RacingLineExpected"

TRACK_PRIM_PATH = "/Root/SM_SD_01"

# Coordinate mapping mode:
# - "fit_to_track_local": auto-fit SVG bbox to TRACK_PRIM local bbox (recommended)
# - "raw_local": use SVG x/y directly as local coords
# - "raw_world_with_offset": old behavior, add TRACK_PRIM world translation
COORD_MODE = "fit_to_track_local"

# SVG y axis points down; USD local y usually points up
INVERT_SVG_Y = True

# Keep original width * factor
WIDTH_SCALE = 1.0

# Local Z on track (slightly above asphalt to avoid z-fighting)
LOCAL_Z_ABOVE_TRACK = 1.5


LINE_RE = re.compile(
    r'<line x1="(?P<x1>[\d\.-]+)" y1="(?P<y1>[\d\.-]+)" '
    r'x2="(?P<x2>[\d\.-]+)" y2="(?P<y2>[\d\.-]+)" '
    r'stroke="rgb\((?P<r>\d+),(?P<g>\d+),(?P<b>\d+)\)" '
    r'stroke-width="(?P<w>[\d\.-]+)" stroke-linecap="round"/>'
)


def parse_svg_segments(svg_text: str):
    segs = []
    for m in LINE_RE.finditer(svg_text):
        x1 = float(m.group("x1"))
        y1 = float(m.group("y1"))
        x2 = float(m.group("x2"))
        y2 = float(m.group("y2"))
        r = int(m.group("r"))
        g = int(m.group("g"))
        b = int(m.group("b"))
        w = float(m.group("w"))
        segs.append((x1, y1, x2, y2, r, g, b, w))
    return segs


def track_translation(stage, prim_path: str):
    prim = stage.GetPrimAtPath(prim_path)
    if not prim.IsValid():
        return (0.0, 0.0, 0.0)
    attr = prim.GetAttribute("xformOp:transform")
    if not attr.IsValid():
        return (0.0, 0.0, 0.0)
    m = attr.Get()
    if m is None:
        return (0.0, 0.0, 0.0)
    return (float(m[3][0]), float(m[3][1]), float(m[3][2]))


def track_local_to_world_matrix(stage, prim_path: str):
    prim = stage.GetPrimAtPath(prim_path)
    if not prim.IsValid():
        raise RuntimeError(f"Invalid track prim: {prim_path}")
    xformable = UsdGeom.Xformable(prim)
    return xformable.ComputeLocalToWorldTransform(0.0)


def get_local_extent_xy(stage, prim_path: str):
    prim = stage.GetPrimAtPath(prim_path)
    if not prim.IsValid():
        raise RuntimeError(f"Invalid track prim: {prim_path}")
    b = UsdGeom.Boundable(prim)
    ext_attr = b.GetExtentAttr()
    if not ext_attr.IsValid():
        raise RuntimeError(f"No extent on prim: {prim_path}")
    ext = ext_attr.Get()
    if not ext or len(ext) < 2:
        raise RuntimeError(f"Invalid extent value on prim: {prim_path}")
    mn, mx = ext[0], ext[1]
    return float(mn[0]), float(mx[0]), float(mn[1]), float(mx[1]), float(mn[2]), float(mx[2])


def svg_bbox(segs):
    xs = []
    ys = []
    for x1, y1, x2, y2, *_ in segs:
        xs.extend([x1, x2])
        ys.extend([y1, y2])
    return min(xs), max(xs), min(ys), max(ys)


def map_svg_to_track_local(segs, track_bounds):
    tx_min, tx_max, ty_min, ty_max, tz_min, _tz_max = track_bounds
    sx_min, sx_max, sy_min, sy_max = svg_bbox(segs)

    sx_span = max(1e-9, sx_max - sx_min)
    sy_span = max(1e-9, sy_max - sy_min)
    tx_span = max(1e-9, tx_max - tx_min)
    ty_span = max(1e-9, ty_max - ty_min)

    # uniform scale to preserve shape
    s = min(tx_span / sx_span, ty_span / sy_span)

    # center align
    svg_cx = 0.5 * (sx_min + sx_max)
    svg_cy = 0.5 * (sy_min + sy_max)
    trk_cx = 0.5 * (tx_min + tx_max)
    trk_cy = 0.5 * (ty_min + ty_max)

    mapped = []
    for x1, y1, x2, y2, r, g, b, w in segs:
        y1m = (2.0 * svg_cy - y1) if INVERT_SVG_Y else y1
        y2m = (2.0 * svg_cy - y2) if INVERT_SVG_Y else y2
        nx1 = (x1 - svg_cx) * s + trk_cx
        ny1 = (y1m - svg_cy) * s + trk_cy
        nx2 = (x2 - svg_cx) * s + trk_cx
        ny2 = (y2m - svg_cy) * s + trk_cy
        mapped.append((nx1, ny1, nx2, ny2, r, g, b, w))
    z_local = tz_min + LOCAL_Z_ABOVE_TRACK
    return mapped, z_local


def build_points_colors(segs, z_value):
    # Stitch into one ordered polyline
    points = [Gf.Vec3f(segs[0][0], segs[0][1], z_value)]
    colors = [Gf.Vec3f(segs[0][4] / 255.0, segs[0][5] / 255.0, segs[0][6] / 255.0)]

    for x1, y1, x2, y2, r, g, b, _w in segs:
        points.append(Gf.Vec3f(x2, y2, z_value))
        colors.append(Gf.Vec3f(r / 255.0, g / 255.0, b / 255.0))
    return points, colors


def segs_local_to_world(segs, local_to_world):
    out = []
    for x1, y1, x2, y2, r, g, b, w in segs:
        p1 = local_to_world.Transform(Gf.Vec3d(float(x1), float(y1), 0.0))
        p2 = local_to_world.Transform(Gf.Vec3d(float(x2), float(y2), 0.0))
        out.append((float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]), r, g, b, w))
    return out


def main():
    if not SVG_PATH.exists():
        raise FileNotFoundError(f"SVG not found: {SVG_PATH}")

    stage = omni.usd.get_context().get_stage()
    if stage is None:
        raise RuntimeError("No opened stage in Isaac Sim.")

    segs = parse_svg_segments(SVG_PATH.read_text(encoding="utf-8"))
    if not segs:
        raise RuntimeError("No colored <line ...> segments found in SVG.")

    if COORD_MODE == "fit_to_track_local":
        track_bounds = get_local_extent_xy(stage, TRACK_PRIM_PATH)
        segs, z_value = map_svg_to_track_local(segs, track_bounds)
        # keep curve as independent prim under /Root, so map local track XY to world XY
        l2w = track_local_to_world_matrix(stage, TRACK_PRIM_PATH)
        segs = segs_local_to_world(segs, l2w)
        # z_value should also be in world
        pz = l2w.Transform(Gf.Vec3d(0.0, 0.0, z_value))
        z_value = float(pz[2])
        tx = ty = tz = 0.0
    elif COORD_MODE == "raw_world_with_offset":
        tx, ty, tz = track_translation(stage, TRACK_PRIM_PATH)
        segs = [(x1 + tx, y1 + ty, x2 + tx, y2 + ty, r, g, b, w) for x1, y1, x2, y2, r, g, b, w in segs]
        z_value = tz + LOCAL_Z_ABOVE_TRACK
    else:
        tx = ty = tz = 0.0
        z_value = LOCAL_Z_ABOVE_TRACK

    points, colors = build_points_colors(segs, z_value)
    width = float(segs[0][7]) * WIDTH_SCALE

    # Replace old prim if exists
    if stage.GetPrimAtPath(CURVE_PRIM_PATH).IsValid():
        stage.RemovePrim(CURVE_PRIM_PATH)

    curve = UsdGeom.BasisCurves.Define(stage, Sdf.Path(CURVE_PRIM_PATH))
    curve.CreateTypeAttr(UsdGeom.Tokens.linear)
    curve.CreateCurveVertexCountsAttr(Vt.IntArray([len(points)]))
    curve.CreatePointsAttr(Vt.Vec3fArray(points))
    curve.CreateWidthsAttr(Vt.FloatArray([width] * len(points)))

    # Per-vertex color so the speed gradient remains visible
    color_pv = curve.CreateDisplayColorPrimvar(UsdGeom.Tokens.vertex)
    color_pv.Set(Vt.Vec3fArray(colors))

    print(f"[OK] created {CURVE_PRIM_PATH} with {len(points)} points")
    print(f"[INFO] mode={COORD_MODE}, z={z_value:.3f}, width={width:.3f}")


if __name__ == "__main__":
    main()
