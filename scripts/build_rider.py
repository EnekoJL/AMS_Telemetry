"""Build the dummy rider of the animation: frontend/vendor/rider/rider.glb.

Only needed to change how it looks (the .glb is in the repo):
    pip install numpy scikit-image fast-simplification      (and node, for the rest posture)
    python scripts/build_rider.py

One-piece leather suit and race helmet, modelled with distance functions in the
REST posture of frontend/js/rider_pose.js and skinned to its bones. The file of the
repo is a plain figure: no real person, brand or team artwork in it.

    python scripts/build_rider.py --livery FOLDER OUT.glb

paints it with the real suit and helmet (rider_livery.py; also needs pillow and
pymupdf). That one is private like the bike: OUT must be outside the repository
or in logs/, which git ignores.
"""
import argparse
import io
import json
import struct
import subprocess
from pathlib import Path

import fast_simplification
import numpy as np
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend/vendor/rider/rider.glb"
BODY_MM = 6
BODY_TRIANGLES = 48_000
LEATHER, STRETCH, GLOVE, SEAM = (0.026, 0.028, 0.031), (0.011, 0.012, 0.013), (0.013, 0.014, 0.015), (0.005, 0.005, 0.006)     # linear RGB
PLATE, SLIDER, ACCENT = (0.06, 0.063, 0.067), (0.3, 0.31, 0.32), (0.045, 0.418, 0.067)
SIDES = ("left", "right")


def rest():
    code = ("import * as R from './frontend/js/rider_pose.js'; const p = R.riderPose(R.REST);"
            "console.log(JSON.stringify({pose: p, frames: R.boneFrames(p), bones: R.BONES}))")
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, check=True, capture_output=True, text=True).stdout)


# ---------- distance functions (points: (3, n) in the frame of a bone) ----------
def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def join(k, *parts):
    d = parts[0]
    for p in parts[1:]:
        d = smin(d, p, k)
    return d


def ell(p, c, r):
    q = p - np.array(c, float)[:, None]
    r = np.array(r, float)[:, None]
    k0, k1 = np.linalg.norm(q / r, axis=0), np.linalg.norm(q / r**2, axis=0)
    return k0 * (k0 - 1) / np.maximum(k1, 1e-9)


def cone(p, a, b, ra, rb):
    a, b = np.array(a, float), np.array(b, float)
    ab = b - a
    t = np.clip((ab @ (p - a[:, None])) / (ab @ ab), 0, 1)
    return np.linalg.norm(p - a[:, None] - ab[:, None] * t, axis=0) - (ra + (rb - ra) * t)


def box(p, c, half, r):
    q = np.abs(p - np.array(c, float)[:, None]) - (np.array(half, float)[:, None] - r)
    return np.linalg.norm(np.maximum(q, 0), axis=0) + np.minimum(q.max(axis=0), 0) - r


def ramp(d, w=0.004):
    """1 inside, 0 outside, soft edge."""
    return np.clip(0.5 - d / w, 0, 1)


def paint(col, color, k):
    return col + (np.array(color)[:, None] - col) * k


def seam(q, w=0.0035):
    """1 on the line q = 0."""
    return np.exp(-(q / w) ** 2)


def angle(p):
    """Around a limb: 0 = front of the joint, pi = behind."""
    return np.abs(np.arctan2(p[2], p[0]))


# ---------- the suit, bone by bone: x of a limb points to the front of the joint ----------
def body_parts(at, B):
    """{bone: (distance, colour)}; at(bone) gives the points in its frame.
    Hard pieces (cups, hump, cuffs) are joined with a sharp edge, muscles with a soft one."""
    parts = {}
    flat = lambda p, c: np.repeat(np.array(c)[:, None], p.shape[1], 1)

    def stitched(d, col, *lines):
        k = np.clip(sum(lines), 0, 1)
        return d + 0.0028 * k, paint(col, SEAM, 0.85 * k)

    def accordion(p, y0, half, pitch, mask):
        return 0.0026 * np.sin(p[1] * 2 * np.pi / pitch) * ramp(np.abs(p[1] - y0) - half, 0.012) * mask

    def hard(d, col, piece, color):
        return np.minimum(d, piece), paint(paint(col, SEAM, 0.7 * ramp(np.abs(piece - d) - 0.002, 0.003) * (np.minimum(piece, d) < 0.02)), color, ramp(piece - d + 0.001, 0.003))

    # trunk: +x = back, y up along the spine, z = left
    p = at("pelvis")
    d = join(0.06, ell(p, (0, 0.0, 0), (0.112, 0.125, 0.155)), ell(p, (0.035, -0.04, 0.058), (0.092, 0.098, 0.09)), ell(p, (0.035, -0.04, -0.058), (0.092, 0.098, 0.09)), ell(p, (0.05, -0.02, 0), (0.078, 0.1, 0.1)))
    parts["pelvis"] = stitched(d, flat(p, LEATHER), seam(p[1] - 0.075))

    p = at("belly")
    d = join(0.05, ell(p, (-0.005, -0.09, 0), (0.098, 0.12, 0.138)), ell(p, (0, 0.03, 0), (0.105, 0.13, 0.15)))
    low_back = ramp(np.abs(p[1] + 0.055) - 0.05, 0.004) * ramp(np.abs(p[2]) - 0.105, 0.004) * (p[0] > 0.02)
    parts["belly"] = stitched(d + accordion(p, -0.055, 0.045, 0.02, low_back), paint(flat(p, LEATHER), STRETCH, low_back), seam(np.abs(p[2]) - 0.108) * (p[0] > 0.0))

    p = at("chest")
    d = join(0.05, ell(p, (0.0, -0.1, 0), (0.115, 0.15, 0.162)), ell(p, (0.005, -0.01, 0), (0.095, 0.09, 0.176)))
    hump = join(0.03, ell(p, (0.086, -0.1, 0), (0.046, 0.14, 0.07)), ell(p, (0.084, -0.035, 0), (0.054, 0.068, 0.058)))
    d, col = stitched(d, flat(p, LEATHER), seam(np.abs(p[2]) - 0.112 - 0.25 * (p[1] + 0.1)), seam(p[1] + 0.16) * (p[0] < 0), seam(p[2]) * (p[0] < 0))
    d, col = hard(d, col, hump, PLATE)
    parts["chest"] = (d, paint(col, ACCENT, ramp(np.abs(p[2]) - 0.006, 0.003) * ramp(hump - 0.003)))

    p = at("neck")                                  # y into the helmet
    collar = np.maximum(np.abs(cone(p, (0, 0.0, 0), (0, 0.07, 0), 0.077, 0.07)) - 0.005, np.maximum(p[1] - 0.055, -p[1]))
    parts["neck"] = hard(cone(p, (0, -0.01, 0), (0, 0.13, 0), 0.068, 0.056), flat(p, STRETCH), collar, LEATHER)

    for side, s in zip(SIDES, (1, -1)):
        p = at(f"thigh_{side}")
        L, a = 0.42, angle(p)
        d = join(0.04, cone(p, (0.0, 0.0, 0), (0, L, 0), 0.084, 0.054), ell(p, (0.018, 0.15, 0), (0.076, 0.17, 0.076)), ell(p, (-0.02, 0.14, 0), (0.07, 0.15, 0.072)))
        knee = ramp(np.abs(p[1] - 0.315) - 0.042, 0.004) * ramp(a - 1.15, 0.05)
        parts[f"thigh_{side}"] = stitched(d + accordion(p, 0.315, 0.036, 0.018, knee), paint(flat(p, LEATHER), STRETCH, knee),
                                         seam((a - 1.2) * 0.07) * (p[1] > 0.03), seam((a - 2.35) * 0.07) * (p[1] > 0.03), seam(p[1] - 0.262) * (a < 1.2))

        p = at(f"shin_{side}")
        a = angle(p)
        leg = join(0.03, cone(p, (0, 0, 0), (0, 0.41, 0), 0.055, 0.042), ell(p, (-0.026, 0.12, 0), (0.05, 0.12, 0.052)))
        cup = ell(p, (0.024, 0.03, 0), (0.049, 0.1, 0.054))
        boot = join(0.02, cone(p, (-0.006, 0.205, 0), (0, 0.41, 0), 0.061, 0.05), ell(p, (-0.02, 0.24, 0), (0.05, 0.08, 0.05)))
        boot = np.maximum(boot, 0.195 - p[1] + 0.25 * p[0])
        guard = np.maximum(ell(p, (0.022, 0.3, 0), (0.046, 0.115, 0.04)), 0.205 - p[1])
        d, col = stitched(leg, flat(p, LEATHER), seam((a - 2.2) * 0.05), seam(p[1] - 0.15) * (a < 2.2))
        d, col = hard(d, col, cup, PLATE)
        d, col = hard(d, col, boot, GLOVE)
        parts[f"shin_{side}"] = hard(d, col, guard, PLATE)

        p = at(f"foot_{side}")                      # y to the toes, x up
        d = join(0.03, cone(p, (0, 0, 0), (-0.03, -0.045, 0), 0.046, 0.036), cone(p, (0.0, 0.0, 0), (-0.02, 0.15, 0), 0.044, 0.036), cone(p, (-0.02, 0.14, 0), (-0.024, 0.205, 0), 0.036, 0.027))
        d = np.maximum(d, -(p[0] + 0.058))          # flat sole
        d, col = stitched(d, flat(p, GLOVE), seam(p[1] - 0.09) * (p[0] > -0.03))
        d, col = hard(d, col, ell(p, (-0.022, 0.185, 0), (0.024, 0.04, 0.033)), PLATE)
        parts[f"foot_{side}"] = (d, paint(col, STRETCH, ramp(p[0] + 0.043, 0.004)))

        p = at(f"arm_{side}")                       # x to the outside of the elbow
        a = angle(p)
        d = join(0.035, cone(p, (0, 0, 0), (0, 0.29, 0), 0.06, 0.045), ell(p, (0.012, 0.14, 0), (0.054, 0.1, 0.052)), ell(p, (-0.014, 0.13, 0), (0.052, 0.12, 0.05)), ell(p, (0.0, 0.0, 0), (0.068, 0.075, 0.07)))
        inner = ramp(np.abs(p[1] - 0.19) - 0.05, 0.004) * ramp(2.1 - a, 0.05)
        d, col = stitched(d + accordion(p, 0.19, 0.044, 0.018, inner), paint(flat(p, LEATHER), STRETCH, inner), seam((a - 2.05) * 0.05) * (p[1] > 0.06), seam(p[1] - 0.105) * (a < 2.05))
        parts[f"arm_{side}"] = hard(d, col, ell(p, (0.03, 0.012, 0), (0.046, 0.066, 0.056)), PLATE)

        p = at(f"fore_{side}")
        a = angle(p)
        arm = join(0.03, cone(p, (0, 0, 0), (0, 0.24, 0), 0.044, 0.032), ell(p, (0, 0.075, 0), (0.048, 0.09, 0.046)))
        cuff = np.maximum(cone(p, (0, 0.13, 0), (0, 0.235, 0), 0.051, 0.04), 0.125 - p[1])
        d, col = stitched(arm, flat(p, LEATHER), seam((a - 2.0) * 0.045))
        d, col = hard(d, col, ell(p, (0.018, 0.02, 0), (0.037, 0.08, 0.041)), PLATE)
        d, col = hard(d, col, cuff, GLOVE)
        parts[f"fore_{side}"] = (d, paint(col, SEAM, 0.8 * seam(p[1] - 0.2, 0.006) * (cuff < 0.004)))

        p = at(f"hand_{side}")                      # z along the grip, y forwards, x = across the fist
        fist = [box(p, (0.026, -0.03, 0), (0.021, 0.04, 0.043), 0.018)]
        for z in (-0.033, -0.011, 0.011, 0.033):
            curl = [(0.03, 0.0, z), (0.022, 0.028, z), (-0.005, 0.034, z), (-0.026, 0.014, z)]
            fist += [cone(p, i, j, 0.0125, 0.0118) for i, j in zip(curl, curl[1:])]
        fist += [cone(p, (0.012, -0.045, -s * 0.03), (-0.024, -0.012, -s * 0.052), 0.015, 0.012)]
        parts[f"hand_{side}"] = hard(join(0.007, *fist), flat(p, GLOVE), ell(p, (0.042, -0.004, 0), (0.014, 0.022, 0.038)), PLATE)
    return parts


CHAIN = [("pelvis", "belly", 0.06), ("belly", "chest", 0.06), ("chest", "neck", 0.04)]
for _s in SIDES:
    CHAIN += [("pelvis", f"thigh_{_s}", 0.05), (f"thigh_{_s}", f"shin_{_s}", 0.022), (f"shin_{_s}", f"foot_{_s}", 0.02),
              ("chest", f"arm_{_s}", 0.05), (f"arm_{_s}", f"fore_{_s}", 0.022), (f"fore_{_s}", f"hand_{_s}", 0.018)]


def build_body(frames):
    names = [n for n in frames if n != "head" and not n.startswith("slider")]
    axes = {n: (np.array(frames[n]["p"]), np.array([frames[n][k] for k in "xyz"])) for n in names}

    def evaluate(points):
        parts = body_parts(lambda n: axes[n][1] @ (points - axes[n][0][:, None]), frames)
        dist = np.array([parts[n][0] for n in names])
        d = dist.min(axis=0)
        for a, b, k in CHAIN:
            d = np.minimum(d, smin(dist[names.index(a)], dist[names.index(b)], k))
        return d, dist, parts

    joints = np.array([axes[n][0] for n in names])
    lo, hi = joints.min(0) - 0.22, joints.max(0) + 0.22
    step = BODY_MM / 1000
    grid = [np.arange(a, b, step) for a, b in zip(lo, hi)]
    shape = [len(g) for g in grid]
    d = np.concatenate([evaluate(np.stack([np.full(shape[1] * shape[2], x), *(m.ravel() for m in np.meshgrid(grid[1], grid[2], indexing="ij"))]))[0] for x in grid[0]])
    v, tri, normal = surface(d.reshape(shape), lo, step)
    _, dist, parts = evaluate(v.T)

    order, near = np.argsort(dist, axis=0), {n: {n} for n in names}
    for a, b, _ in CHAIN:
        near[a].add(b); near[b].add(a)
    first = order[0]
    allowed = np.array([[n in near[names[i]] for n in names] for i in range(len(names))])[first].T
    w = np.exp(-(dist - dist.min(axis=0)) / 0.02) * allowed
    top = np.argsort(-w, axis=0)[:4]
    weight = np.take_along_axis(w, top, 0)
    weight /= weight.sum(axis=0)
    colour = np.array([parts[n][1] for n in names])                 # (bone, rgb, vertex)
    c = np.einsum("bv,brv->rv", np.exp(-(dist - dist.min(axis=0)) / 0.002) * allowed, colour)
    c /= (np.exp(-(dist - dist.min(axis=0)) / 0.002) * allowed).sum(axis=0)
    # shade of the folds: how soon the way out of the surface is blocked
    shade = sum(w * np.clip((h - evaluate((v + normal * h).T)[0]) / h, 0, 1) for h, w in ((0.012, 0.25), (0.03, 0.3), (0.06, 0.3), (0.11, 0.25)))
    shade = 1 - 0.85 * np.clip(shade * 1.25, 0, 1)
    c = c * shade
    w = w / w.sum(axis=0)
    few, tri = lighten(v, tri)
    _, at = cKDTree(v).query(few)                                   # the fine mesh still gives the light and the colour
    return names, w[:, at], dict(shade=shade[at], pos=few, normal=normal[at], color=c.T[at], joints=top.T[at], weights=weight.T[at], tri=tri)


def lighten(v, tri):
    """The same shape with BODY_TRIANGLES: the graphics card draws them twice per picture."""
    few, tri = fast_simplification.simplify(v.astype("f4"), tri.astype("i4"), target_count=BODY_TRIANGLES, agg=3)
    used, tri = np.unique(tri, return_inverse=True)
    return few[used].astype(float), tri.reshape(-1, 3)


def surface(d, lo, step):
    v, tri, _, _ = marching_cubes(d, 0, spacing=(step,) * 3)
    keep = largest(tri, len(v))
    remap = np.cumsum(keep) - 1
    tri = remap[tri[keep[tri[:, 0]]]]
    v = v[keep]
    g = np.gradient(d, step)
    i = np.clip(v / step, 0, np.array(d.shape) - 1.001)
    f = i.astype(int)
    r = i - f
    normal = np.zeros_like(v)
    for corner in np.ndindex(2, 2, 2):
        k = np.prod([r[:, a] if corner[a] else 1 - r[:, a] for a in range(3)], axis=0)
        normal += k[:, None] * np.stack([ga[tuple((f + corner).T)] for ga in g], 1)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    face = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
    if (face * normal[tri[:, 0]]).sum() < 0:                                 # seen from outside, not from inside
        tri = tri[:, ::-1]
    return v + lo, tri, normal


def largest(tri, n):
    """Vertices of every piece but the crumbs."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    e = np.concatenate([tri[:, :2], tri[:, 1:]])
    _, label = connected_components(coo_matrix((np.ones(len(e)), e.T), (n, n)), directed=False)
    return (np.bincount(label) > 60)[label]


# ---------- race helmet: looks to -x, y up, origin in the middle of the head ----------
# height, reach to the front, to the back and half width of the shell, m (30 x 26 x 25 cm, a real one)
PROFILE = np.array([(-0.122, 0.094, 0.070, 0.083), (-0.113, 0.121, 0.090, 0.098), (-0.092, 0.147, 0.103, 0.108), (-0.066, 0.156, 0.114, 0.115), (-0.035, 0.151, 0.125, 0.121),
                    (0.0, 0.142, 0.134, 0.1245), (0.035, 0.130, 0.138, 0.1235), (0.068, 0.108, 0.129, 0.113), (0.096, 0.077, 0.104, 0.091), (0.114, 0.047, 0.073, 0.064), (0.125, 0.019, 0.034, 0.030), (0.127, 0.0005, 0.0005, 0.0005)])
WHITE, BLACK, GLASS = (0.74, 0.76, 0.75), (0.012, 0.013, 0.014), (0.006, 0.007, 0.009)


def shell_point(y, turn):
    """Point of the shell at a height; turn: 0 = front, + = left, radians."""
    from scipy.interpolate import PchipInterpolator
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(PROFILE, axis=0), axis=1))]
    at = np.interp(y, PROFILE[:, 0], t)
    for _ in range(3):                                         # height -> place along the smooth profile
        fine = np.linspace(0, t[-1], 2000)
        at = np.interp(y, np.maximum.accumulate(PchipInterpolator(t, PROFILE[:, 0])(fine)), fine)
    front, back, half = (PchipInterpolator(t, PROFILE[:, k])(at) for k in (1, 2, 3))
    c, s, n = np.cos(turn), np.sin(turn), 2.15
    r = (np.abs(c / np.where(c > 0, front, back)) ** n + np.abs(s / half) ** n) ** (-1 / n)
    return np.stack([-r * c, y, r * s], -1)


def shell_normal(y, turn):
    e = 1e-3
    lo, hi = np.maximum(y - e, PROFILE[0, 0]), np.minimum(y + e, 0.1268)
    n = np.cross(shell_point(y, turn + e) - shell_point(y, turn - e), shell_point(hi, turn) - shell_point(lo, turn))
    return n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)


def layer(turn, low, high, lift, color, rows=14, skirt=0.003):
    """Piece that follows the shell between two heights, lifted from it, with closed edges."""
    k = np.linspace(0, 1, rows)
    y = low + (high - low) * k[:, None]
    up = np.broadcast_to(lift(k[:, None], turn) if callable(lift) else lift, y.shape).copy()
    turn = np.broadcast_to(turn, y.shape)
    pad = lambda a: np.pad(a, 1, mode="edge")
    y, turn, up = pad(y), pad(turn), pad(up)
    up[[0, -1]] = up[:, [0, -1]] = -skirt
    return {**sheet(shell_point(y, turn) + shell_normal(y, turn) * up[..., None], color), "uv": shell_uv(y, turn)}


def shell_uv(y, turn):
    """Place on the unrolled helmet (rider_livery.helmet_texture), v downwards."""
    v = 0.5 + np.arcsin(np.clip(y / 0.1272, -1, 1)) / np.pi
    return np.stack([turn / (2 * np.pi) + 0.5, 1 - v], -1).reshape(-1, 2)


def sheet(p, color):
    r, c = p.shape[:2]
    i = np.arange(r * c).reshape(r, c)
    a, b, d, e = (q.ravel() for q in (i[:-1, :-1], i[:-1, 1:], i[1:, :-1], i[1:, 1:]))
    v, tri = p.reshape(-1, 3), np.concatenate([np.stack([a, b, d], 1), np.stack([b, e, d], 1)])
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, tri[:, k], np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]))
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return dict(pos=v, normal=n, color=np.broadcast_to(np.array(color, float), v.shape).copy() if np.ndim(color) == 1 else color, tri=tri)


def merge(parts):
    at = np.cumsum([0] + [len(p["pos"]) for p in parts])
    return {**{k: np.concatenate([p[k] for p in parts]) for k in parts[0] if k != "tri"}, "tri": np.concatenate([p["tri"] + a for p, a in zip(parts, at)])}


def build_helmet(painted=False):
    own = lambda part: {**part, "uv": np.full((len(part["pos"]), 2), (0.5, 0.985))}         # keeps its own colour
    white = (0.93, 0.93, 0.93) if painted else WHITE
    deg = np.pi / 180
    around = np.linspace(-np.pi, np.pi, 97)
    y = np.interp(np.linspace(0, 1, 46), np.linspace(0, 1, len(PROFILE)), PROFILE[:, 0])
    yy, tt = np.meshgrid(y, around, indexing="ij")
    p = shell_point(yy, tt)
    base = {**sheet(p, white), "uv": shell_uv(yy, tt)}
    base["normal"] = np.where((yy.ravel() < 0.1262)[:, None], shell_normal(yy, tt).reshape(-1, 3), (0, 1, 0))
    rim = own(sheet(np.stack([p[0] * (k, 1, k) + (0, up, 0) for k, up in ((0.55, 0.05), (0.8, 0.012), (0.93, 0.0), (1.0, 0.0))]), BLACK))      # lining at the neck
    trim = layer(around, np.full(97, -0.1215), np.full(97, -0.112), 0.0012, BLACK, 5)

    eye = lambda grow, end: (lambda t: (t, 0.030 + 0.010 * np.abs(t / (end * deg)) ** 4 - (0.057 - 0.012 * (t / (end * deg)) ** 2 + grow) * np.maximum(1 - np.abs(t / (end * deg)) ** 5, 0.0) ** 0.4,
                                        0.030 + 0.010 * np.abs(t / (end * deg)) ** 4 + (0.057 - 0.012 * (t / (end * deg)) ** 2 + grow) * np.maximum(1 - np.abs(t / (end * deg)) ** 5, 0.0) ** 0.4))(np.sin(np.linspace(-90, 90, 121) * deg) * end * deg)
    gasket, visor = layer(*eye(0.004, 112), 0.0012, BLACK), layer(*eye(0.0, 109), 0.0034, GLASS, 20)

    def spot(turn0, y0, wide, tall, lift, color, sides=(1, -1)):
        out = []
        for s in sides:
            k = np.sin(np.linspace(-90, 90, 25) * deg)
            h = tall * np.maximum(1 - k**4, 0) ** 0.5
            out.append(layer((s * turn0 + k * wide) * deg, y0 - h, y0 + h, lift, color, 8, 0.002))
        return out

    t = np.linspace(28, 172, 60) * deg
    mid, half = np.interp(t / deg, (28, 90, 172), (-0.074, -0.056, -0.050)), 0.0075 * np.sin(np.clip((t / deg - 28) / 144, 0, 1) * np.pi) ** 0.6
    stripes = [layer(*(a[::o] for a in (s * t, mid - half, mid + half)), 0.0008, ACCENT, 5, 0.001) for s, o in ((1, 1), (-1, -1))]
    fin_t = np.linspace(180 - 50, 180 + 50, 49) * deg
    side = np.clip((1 - np.abs(np.linspace(-1, 1, 49)) ** 3), 0, 1)
    fin = layer(fin_t, np.full(49, -0.030) + 0.012 * (1 - side), np.full(49, 0.095), lambda k, _: 0.001 + 0.020 * side * np.interp(k, (0, 0.06, 0.12, 0.55, 1), (0.88, 1.0, 0.94, 0.42, 0)), white, 22)
    lip = layer(fin_t, np.full(49, -0.029) + 0.012 * (1 - side), np.full(49, -0.025) + 0.010 * (1 - side), lambda k, _: 0.0018 + 0.0203 * side, BLACK, 4, -0.0005)
    dark = spot(0, -0.082, 17, 0.0075, 0.0006, BLACK, (1,)) + spot(33, 0.102, 7, 0.004, 0.0006, BLACK) + spot(38, -0.09, 7, 0.005, 0.0006, BLACK) + spot(98, 0.040, 4.5, 0.009, 0.0042, (0.03, 0.032, 0.034))
    if painted:                                                # the photos bring the stripes and the vents
        stripes, dark = [], [dark[0], *dark[-2:]]
    return {"shell": merge([base, rim, own(trim), own(gasket), fin, own(lip), *stripes, *map(own, dark)]), "visor": visor}


def build_slider(color=SLIDER):
    """Knee slider: y away from the knee, z along the shin."""
    step, lo = 0.004, np.array([-0.06, 0.02, -0.08])
    grid = [np.arange(a, b, step) for a, b in zip(lo, (0.06, 0.11, 0.08))]
    p = np.stack([m.ravel() for m in np.meshgrid(*grid, indexing="ij")])
    d = np.maximum(ell(p, (0, 0.05, 0), (0.042, 0.04, 0.058)), p[1] - 0.083)
    v, tri, normal = surface(d.reshape([len(g) for g in grid]), lo, step)
    return dict(pos=v, normal=normal, color=np.repeat(np.array(color)[None], len(v), 0), tri=tri)


# ---------- GLB ----------
def write(path, names, frames, meshes, images=None):
    blob, views, accessors = bytearray(), [], []

    def put(a, kind, ctype, target=None, norm=False, bounds=False):
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes, **({"target": target} if target else {})})
        blob.extend(a.tobytes())
        accessors.append({"bufferView": len(views) - 1, "componentType": ctype, "count": len(a), "type": kind, **({"normalized": True} if norm else {}),
                          **({"min": a.min(0).tolist(), "max": a.max(0).tolist()} if bounds else {})})
        return len(accessors) - 1

    mats = [("suit", 0.55), ("shell", 0.22), ("visor", 0.05), ("slider", 0.7)]
    out = []
    for name, m in meshes.items():
        rgba = np.column_stack([m["color"], np.ones(len(m["pos"]))])
        face = np.cross(*(m["pos"][m["tri"][:, k]] - m["pos"][m["tri"][:, 0]] for k in (1, 2)))
        assert ((face * m["normal"][m["tri"][:, 0]]).sum(1) > 0).mean() > 0.97, f"{name}: faces inside out"
        attr = {"POSITION": put(m["pos"].astype("<f4"), "VEC3", 5126, 34962, bounds=True),
                "NORMAL": put(np.column_stack([np.round(m["normal"] * 127), np.zeros(len(m["pos"]))]).astype("i1"), "VEC3", 5120, 34962, True),
                "COLOR_0": put(np.round(np.clip(rgba, 0, 1) * 65535).astype("<u2"), "VEC4", 5123, 34962, True)}
        views[accessors[attr["NORMAL"]]["bufferView"]]["byteStride"] = 4
        if images and "uv" in m:
            attr["TEXCOORD_0"] = put(m["uv"].astype("<f4"), "VEC2", 5126, 34962)
        if "joints" in m:
            w = np.round(m["weights"] * 255).astype(int)
            w[:, 0] += 255 - w.sum(1)
            attr["JOINTS_0"] = put(m["joints"].astype("u1"), "VEC4", 5121, 34962)
            attr["WEIGHTS_0"] = put(w.astype("u1"), "VEC4", 5121, 34962, True)
        out.append({"name": name, "primitives": [{"attributes": attr, "indices": put(m["tri"].astype("<u4").ravel(), "SCALAR", 5125, 34963),
                                                  "material": [k for k, _ in mats].index(name if name != "body" else "suit")}]})
    materials = [{"name": n, "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": r}} for n, r in mats]
    pictures = {}
    for i, (name, image) in enumerate((images or {}).items()):
        data = io.BytesIO()
        image.save(data, "JPEG", quality=90, subsampling=0)
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data.getvalue())})
        blob.extend(data.getvalue())
        pictures.setdefault("images", []).append({"bufferView": len(views) - 1, "mimeType": "image/jpeg"})
        pictures.setdefault("textures", []).append({"source": i})
        materials[[k for k, _ in mats].index(name)]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": i}
    bones = list(frames)
    nodes = [{"name": n, "matrix": np.block([[np.array([frames[n][k] for k in "xyz"]), np.zeros((3, 1))], [np.array(frames[n]["p"]), 1]]).ravel().tolist()} for n in bones]
    inverse = np.array([np.linalg.inv(np.array(nodes[bones.index(n)]["matrix"]).reshape(4, 4)) for n in names]).astype("<f4").reshape(-1, 16)
    ibm = put(inverse, "MAT4", 5126)
    index = {m["name"]: i for i, m in enumerate(out)}
    nodes.append({"name": "body", "mesh": index["body"], "skin": 0})
    for bone, parts in {"head": ["shell", "visor"], "slider_left": ["slider"], "slider_right": ["slider"]}.items():
        nodes[bones.index(bone)]["children"] = list(range(len(nodes), len(nodes) + len(parts)))
        nodes += [{"name": f"{bone}_{k}", "mesh": index[k]} for k in parts]
    doc = {"asset": {"version": "2.0", "generator": "scripts/build_rider.py"}, "scene": 0, "scenes": [{"nodes": list(range(len(bones) + 1))}], "nodes": nodes, "meshes": out,
           "skins": [{"joints": [bones.index(n) for n in names], "inverseBindMatrices": ibm}], "accessors": accessors, "bufferViews": views,
           "materials": materials, **pictures}
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"] = [{"byteLength": len(blob)}]
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)) + struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(blob), 0x004E4942) + blob)


if __name__ == "__main__":
    ask = argparse.ArgumentParser(description="Build the rider of the animation")
    ask.add_argument("--livery", nargs=2, metavar=("FOLDER", "OUT"), help="suit PDF and helmet photos; where to write the painted (private) model")
    livery = ask.parse_args().livery
    out = Path(livery[1]).resolve() if livery else OUT
    if livery and out.is_relative_to(ROOT) and not out.is_relative_to(ROOT / "logs"):
        ask.error("the painted model is private: write it in logs/ or outside the repository")
    r = rest()
    names, weight, body = build_body(r["frames"])
    images = None
    if livery:
        import rider_livery as paint_shop
        images = {"suit": paint_shop.load_sheet(livery[0]), "shell": paint_shop.helmet_texture(livery[0], shell_point, shell_normal)}
        body = paint_shop.suit_uv(body, names, r["frames"], weight)
    meshes = {"body": body, **build_helmet(bool(livery)), "slider": build_slider(PLATE if livery else SLIDER)}
    write(out, names, r["frames"], meshes, images)
    print({k: len(m["tri"]) for k, m in meshes.items()}, f"{out.stat().st_size / 1e6:.1f} MB")
