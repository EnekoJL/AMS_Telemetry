"""Build the dummy rider of the animation: frontend/vendor/rider/rider.glb.

Only needed to change how it looks (the .glb is in the repo):
    pip install numpy scikit-image      (and node, for the rest posture)
    python scripts/build_rider.py

One-piece leather suit and race helmet, modelled with distance functions in the
REST posture of frontend/js/rider_pose.js and skinned to its bones. It is an
invented figure: no real person, brand or team artwork in it.
"""
import json
import struct
import subprocess
from pathlib import Path

import numpy as np
from skimage.measure import marching_cubes

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend/vendor/rider/rider.glb"
BODY_MM, HELMET_MM = 8, 5
LEATHER, STRETCH, GLOVE = (0.05, 0.054, 0.058), (0.02, 0.021, 0.023), (0.025, 0.027, 0.029)       # linear RGB
PLATE, SLIDER, ACCENT = (0.11, 0.115, 0.12), (0.3, 0.31, 0.32), (0.045, 0.418, 0.067)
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


# ---------- the suit, bone by bone: x of a limb points to the front of the joint ----------
def body_parts(at, B):
    """{bone: (distance, colour)}; at(bone) gives the points in its frame."""
    parts = {}
    flat = lambda p, c: np.repeat(np.array(c)[:, None], p.shape[1], 1)

    # trunk: +x = back, y up along the spine, z = left
    p = at("pelvis")
    d = join(0.05, ell(p, (0, 0.0, 0), (0.115, 0.125, 0.158)), ell(p, (0.045, -0.045, 0.072), (0.098, 0.1, 0.088)), ell(p, (0.045, -0.045, -0.072), (0.098, 0.1, 0.088)))
    parts["pelvis"] = (d, paint(flat(p, LEATHER), PLATE, ramp(ell(p, (0.09, -0.06, 0), (0.09, 0.075, 0.12)))))
    p = at("belly")
    d = join(0.05, ell(p, (-0.005, -0.09, 0), (0.1, 0.12, 0.14)), ell(p, (0, 0.03, 0), (0.105, 0.13, 0.15)))
    ribs = 0.0022 * np.sin(p[1] * 2 * np.pi / 0.019) * ramp(np.abs(p[1] + 0.05) - 0.05, 0.02) * (p[0] > 0)
    parts["belly"] = (d + ribs, paint(flat(p, LEATHER), STRETCH, ramp(np.abs(p[1] + 0.05) - 0.055) * (p[0] > 0.02)))
    p = at("chest")
    hump = join(0.03, ell(p, (0.085, -0.055, 0), (0.05, 0.14, 0.07)), ell(p, (0.08, 0.03, 0), (0.055, 0.085, 0.058)))
    d = join(0.05, ell(p, (0.0, -0.1, 0), (0.115, 0.15, 0.162)), ell(p, (0.005, -0.01, 0), (0.095, 0.09, 0.178)), cone(p, (0, 0.02, 0), (-0.02, 0.12, 0), 0.075, 0.06))
    d = smin(d, hump, 0.025)
    col = paint(flat(p, LEATHER), PLATE, ramp(hump - 0.002))
    parts["chest"] = (d, paint(col, ACCENT, ramp(np.abs(p[2]) - 0.007) * ramp(hump - 0.004)))

    for side, s in zip(SIDES, (1, -1)):
        p = at(f"thigh_{side}")
        L = 0.42
        d = join(0.04, cone(p, (0.0, 0.0, 0), (0, L, 0), 0.088, 0.055), ell(p, (0.018, 0.15, 0), (0.078, 0.17, 0.08)), ell(p, (-0.02, 0.14, 0), (0.07, 0.15, 0.072)))
        ribs = 0.002 * np.sin(p[1] * 2 * np.pi / 0.018) * ramp(np.abs(p[1] - 0.325) - 0.035, 0.02) * (p[0] > 0)
        col = paint(flat(p, LEATHER), STRETCH, ramp(np.abs(p[1] - 0.325) - 0.038) * (p[0] > 0))
        parts[f"thigh_{side}"] = (d + ribs, col)

        p = at(f"shin_{side}")
        cup = ell(p, (0.03, 0.02, 0), (0.05, 0.085, 0.056))
        leg = join(0.03, cone(p, (0, 0, 0), (0, 0.41, 0), 0.056, 0.043), ell(p, (-0.026, 0.12, 0), (0.05, 0.12, 0.053)), cup)
        boot = join(0.02, cone(p, (-0.004, 0.2, 0), (0, 0.41, 0), 0.06, 0.05), ell(p, (0.03, 0.29, 0), (0.035, 0.12, 0.036)))
        col = paint(flat(p, LEATHER), PLATE, ramp(cup - 0.003))
        col = paint(col, GLOVE, ramp(boot - leg + 0.002))
        parts[f"shin_{side}"] = (np.minimum(leg, boot), paint(col, PLATE, ramp(ell(p, (0.045, 0.29, 0), (0.035, 0.1, 0.03)))))

        p = at(f"foot_{side}")                      # y to the toes, x up
        d = join(0.03, cone(p, (0, 0, 0), (-0.03, -0.045, 0), 0.046, 0.036), cone(p, (0.0, 0.0, 0), (-0.02, 0.15, 0), 0.044, 0.036), cone(p, (-0.02, 0.14, 0), (-0.024, 0.205, 0), 0.036, 0.027))
        d = np.maximum(d, -(p[0] + 0.058))          # flat sole
        parts[f"foot_{side}"] = (d, paint(flat(p, GLOVE), PLATE, ramp(p[0] + 0.045, 0.006)))

        p = at(f"arm_{side}")
        cup = ell(p, (-0.012, 0.0, 0), (0.07, 0.075, 0.072))
        d = join(0.035, cone(p, (0, 0, 0), (0, 0.29, 0), 0.06, 0.045), ell(p, (0.012, 0.14, 0), (0.054, 0.1, 0.052)), ell(p, (-0.014, 0.13, 0), (0.052, 0.12, 0.05)), cup)
        parts[f"arm_{side}"] = (d, paint(flat(p, LEATHER), PLATE, ramp(ell(p, (-0.03, 0.0, 0), (0.06, 0.06, 0.055)))))

        p = at(f"fore_{side}")
        cup = ell(p, (-0.018, 0.01, 0), (0.04, 0.075, 0.042))
        arm = join(0.03, cone(p, (0, 0, 0), (0, 0.24, 0), 0.044, 0.032), ell(p, (0, 0.075, 0), (0.048, 0.09, 0.046)), cup)
        cuff = cone(p, (0, 0.13, 0), (0, 0.235, 0), 0.05, 0.039)
        col = paint(flat(p, LEATHER), PLATE, ramp(cup - 0.002))
        parts[f"fore_{side}"] = (np.minimum(arm, cuff), paint(col, GLOVE, ramp(cuff - arm + 0.002)))

        p = at(f"hand_{side}")                      # z along the grip, y forwards, x = across the fist
        fist = [box(p, (0.026, -0.03, 0), (0.021, 0.04, 0.043), 0.018)]
        for z in (-0.033, -0.011, 0.011, 0.033):
            curl = [(0.03, 0.0, z), (0.022, 0.028, z), (-0.005, 0.034, z), (-0.026, 0.014, z)]
            fist += [cone(p, a, b, 0.0125, 0.0118) for a, b in zip(curl, curl[1:])]
        fist += [cone(p, (0.012, -0.045, -s * 0.03), (-0.024, -0.012, -s * 0.052), 0.015, 0.012)]
        d = join(0.007, *fist)
        parts[f"hand_{side}"] = (d, paint(flat(p, GLOVE), PLATE, ramp(ell(p, (0.045, 0.0, 0), (0.014, 0.03, 0.04)))))
    return parts


CHAIN = [("pelvis", "belly", 0.06), ("belly", "chest", 0.06)]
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
    w = np.exp(-(dist - dist.min(axis=0)) / 0.016) * allowed
    top = np.argsort(-w, axis=0)[:4]
    weight = np.take_along_axis(w, top, 0)
    weight /= weight.sum(axis=0)
    colour = np.array([parts[n][1] for n in names])                 # (bone, rgb, vertex)
    c = np.einsum("bv,brv->rv", np.exp(-(dist - dist.min(axis=0)) / 0.002) * allowed, colour)
    c /= (np.exp(-(dist - dist.min(axis=0)) / 0.002) * allowed).sum(axis=0)
    return names, dict(pos=v, normal=normal, color=c.T, joints=top.T, weights=weight.T, tri=tri)


def surface(d, lo, step):
    v, tri, _, _ = marching_cubes(d, 0, spacing=(step,) * 3, gradient_direction="ascent")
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
    return v + lo, tri, normal


def largest(tri, n):
    """Vertices of every piece but the crumbs."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    e = np.concatenate([tri[:, :2], tri[:, 1:]])
    _, label = connected_components(coo_matrix((np.ones(len(e)), e.T), (n, n)), directed=False)
    return (np.bincount(label) > 60)[label]


# ---------- race helmet: looks to -x, y up, origin in the middle of the head ----------
def helmet(p):
    shell = join(0.045, ell(p, (0.012, 0.012, 0), (0.152, 0.138, 0.128)), ell(p, (0.055, 0.0, 0), (0.115, 0.115, 0.115)),
                 ell(p, (-0.084, -0.07, 0), (0.094, 0.056, 0.09)))
    fin = join(0.012, ell(p, (0.135, 0.062, 0), (0.07, 0.017, 0.062)), ell(p, (0.09, 0.09, 0), (0.09, 0.03, 0.055)))
    solid = smin(shell, fin, 0.02)
    solid = np.maximum(solid, -(p[1] + 0.118 + 0.18 * np.maximum(p[0], 0)))                       # open at the neck
    edge = lambda grow: np.maximum(np.maximum(p[1] - (0.05 + grow + 0.10 * (p[0] + 0.1)), -0.026 - grow - p[1] - 0.1 * (p[0] + 0.13)), p[0] + 0.012 - grow)
    return shell, solid, edge


def build_helmet():
    step, lo = HELMET_MM / 1000, np.array([-0.21, -0.16, -0.16])
    grid = [np.arange(a, b, step) for a, b in zip(lo, (0.24, 0.19, 0.16))]
    p = np.stack([m.ravel() for m in np.meshgrid(*grid, indexing="ij")])
    shape = [len(g) for g in grid]
    out = {}
    shell, solid, edge = helmet(p)
    vents = np.minimum(np.minimum(box(p, (-0.17, -0.072, 0), (0.03, 0.009, 0.03), 0.006), box(p, (-0.115, 0.108, 0.035), (0.04, 0.02, 0.009), 0.006)), box(p, (-0.115, 0.108, -0.035), (0.04, 0.02, 0.009), 0.006))
    outer = np.maximum(np.maximum(solid, -np.maximum(edge(0), -(shell + 0.012))), -np.maximum(vents, -(shell + 0.008)))
    visor = np.maximum(np.maximum(shell + 0.0025, -(shell + 0.014)), edge(0.006))
    for name, d in (("shell", outer), ("visor", visor)):
        v, tri, normal = surface(d.reshape(shape), lo, step)
        q = v.T
        s, _, e = helmet(q)
        c = np.repeat(np.array((0.72, 0.74, 0.73) if name == "shell" else (0.006, 0.008, 0.01))[:, None], len(v), 1)
        if name == "shell":
            band = np.abs(np.abs(q[2]) - 0.03 - 0.05 * np.clip(q[0] + 0.12, 0, 0.3)) - 0.007
            c = paint(c, ACCENT, ramp(band) * (q[1] > 0.045) * ramp(-e(0.012)))
            c = paint(c, (0.004, 0.004, 0.004), ramp(s + 0.004))
        out[name] = dict(pos=v, normal=normal, color=c.T, tri=tri)
    return out


def build_slider():
    """Knee slider: y away from the knee, z along the shin."""
    step, lo = 0.004, np.array([-0.06, 0.02, -0.08])
    grid = [np.arange(a, b, step) for a, b in zip(lo, (0.06, 0.11, 0.08))]
    p = np.stack([m.ravel() for m in np.meshgrid(*grid, indexing="ij")])
    d = np.maximum(ell(p, (0, 0.05, 0), (0.042, 0.04, 0.058)), p[1] - 0.083)
    v, tri, normal = surface(d.reshape([len(g) for g in grid]), lo, step)
    return dict(pos=v, normal=normal, color=np.repeat(np.array(SLIDER)[None], len(v), 0), tri=tri)


# ---------- GLB ----------
def write(path, names, frames, meshes):
    blob, views, accessors = bytearray(), [], []

    def put(a, kind, ctype, target=None, norm=False, bounds=False):
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes, **({"target": target} if target else {})})
        blob.extend(a.tobytes())
        accessors.append({"bufferView": len(views) - 1, "componentType": ctype, "count": len(a), "type": kind, **({"normalized": True} if norm else {}),
                          **({"min": a.min(0).tolist(), "max": a.max(0).tolist()} if bounds else {})})
        return len(accessors) - 1

    mats = [("suit", 0.55), ("shell", 0.28), ("visor", 0.08), ("slider", 0.7)]
    out = []
    for name, m in meshes.items():
        rgba = np.column_stack([m["color"], np.ones(len(m["pos"]))])
        attr = {"POSITION": put(m["pos"].astype("<f4"), "VEC3", 5126, 34962, bounds=True),
                "NORMAL": put(np.column_stack([np.round(m["normal"] * 127), np.zeros(len(m["pos"]))]).astype("i1"), "VEC3", 5120, 34962, True),
                "COLOR_0": put(np.round(np.clip(rgba, 0, 1) * 65535).astype("<u2"), "VEC4", 5123, 34962, True)}
        views[accessors[attr["NORMAL"]]["bufferView"]]["byteStride"] = 4
        if "joints" in m:
            w = np.round(m["weights"] * 255).astype(int)
            w[:, 0] += 255 - w.sum(1)
            attr["JOINTS_0"] = put(m["joints"].astype("u1"), "VEC4", 5121, 34962)
            attr["WEIGHTS_0"] = put(w.astype("u1"), "VEC4", 5121, 34962, True)
        out.append({"name": name, "primitives": [{"attributes": attr, "indices": put(m["tri"].astype("<u4").ravel(), "SCALAR", 5125, 34963),
                                                  "material": [k for k, _ in mats].index(name if name != "body" else "suit")}]})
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
           "materials": [{"name": n, "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": r}} for n, r in mats]}
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"] = [{"byteLength": len(blob)}]
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)) + struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(blob), 0x004E4942) + blob)


if __name__ == "__main__":
    r = rest()
    names, body = build_body(r["frames"])
    meshes = {"body": body, **build_helmet(), "slider": build_slider()}
    write(OUT, names, r["frames"], meshes)
    print({k: len(m["tri"]) for k, m in meshes.items()}, f"{OUT.stat().st_size / 1e6:.1f} MB")
