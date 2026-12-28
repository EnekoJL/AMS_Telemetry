"""Paint for the rider: the suit from its design sheet (front and back view on one
page) and the helmet from three photos (both sides and the back).

Used by build_rider.py --livery. The painted model shows sponsors and the rider's own
helmet: it is never written in the (public) repository, see build_rider.py.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.interpolate import PchipInterpolator, RegularGridInterpolator
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, label
from skimage.transform import ProjectiveTransform

SHEET = 1932                                   # the numbers below are pixels of the page at this size
MIRROR_FRONT, MIRROR_BACK = 960, 2907          # x of a point on the other half = this - x
# height on the page: outer and inner edge of the leg on the left of each view
LEG_FRONT = np.array([(900, 270, 470), (930, 262, 465), (1000, 250, 462), (1100, 238, 432), (1240, 224, 402), (1330, 217, 374), (1395, 200, 348), (1480, 168, 330), (1560, 163, 328), (1700, 161, 306), (1790, 178, 290)], float)
LEG_BACK = np.array([(900, 1228, 1450), (930, 1223, 1450), (1000, 1216, 1448), (1100, 1206, 1412), (1240, 1198, 1375), (1330, 1194, 1344), (1395, 1165, 1320), (1480, 1138, 1303), (1560, 1134, 1299), (1700, 1138, 1266), (1790, 1155, 1262)], float)
# metres from the shoulder: outer and inner edge of the arm on the left of the front view (x, y, x, y)
ARM = np.array([(-0.04, 235, 205, 318, 285), (0.0, 205, 240, 295, 305), (0.11, 150, 330, 224, 392), (0.20, 90, 445, 178, 478), (0.29, 38, 570, 160, 552), (0.42, 62, 705, 183, 692), (0.55, 102, 850, 202, 828)], float)
ARM_BACK_X = 965                               # the same arm in the back view
# metres along the spine from the hips -> height on the page; height -> edges of the trunk
SPINE = np.array([(-0.16, 1004), (-0.12, 990), (0.0, 900), (0.14, 792), (0.45, 265), (0.56, 135)], float)
TRUNK_FRONT = np.array([(130, 385, 575), (180, 372, 590), (235, 335, 625), (300, 320, 636), (360, 318, 640), (420, 300, 658), (500, 282, 678), (600, 293, 666), (680, 297, 662), (815, 281, 680), (900, 270, 690), (1004, 252, 708)], float)
TRUNK_BACK = np.array([(130, 1355, 1552), (180, 1338, 1568), (235, 1275, 1632), (300, 1252, 1655), (430, 1232, 1675), (600, 1256, 1650), (720, 1262, 1645), (815, 1243, 1663), (925, 1226, 1682), (1004, 1214, 1692)], float)
EDGE = 0.93                                    # stay inside the outline of the drawing


def load_sheet(folder):
    import pymupdf
    page = pymupdf.open(next(Path(folder).glob("*.pdf")))[0]
    k = 3072 / page.rect.width
    pix = page.get_pixmap(matrix=pymupdf.Matrix(k, k))
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()
    a[:12] = a[-12:] = 255
    a[:, :12] = a[:, -12:] = 255
    regions, _ = label((a > 250).all(axis=2))
    outside = regions == regions[4, 4]
    near = distance_transform_edt(outside, return_distances=False, return_indices=True)
    a = a[tuple(near)]
    a[:60, :60] = 255                          # plain corner for what keeps its own colour
    return Image.fromarray(a)


def _spread(q):
    """Angle from the middle of a view (+-90 degrees = the seams) -> place across it."""
    return EDGE * (0.75 * np.sin(np.clip(q, -1.75, 1.75)) + 0.25 * q / (np.pi / 2))


def suit_uv(mesh, names, frames, weight):
    """Page coordinates (0..1) for every corner of the suit. Corners on a seam are doubled;
    the triangles across a seam are cut small first, or it would look like a saw."""
    mesh = {**mesh, "weight": weight.T}
    for _ in range(2):
        maps, label, tri = _pages(mesh, names, frames)
        mesh = _split(mesh, (label[tri] != label[tri][:, :1]).any(axis=1))
    maps, label, tri = _pages(mesh, names, frames)
    corner = label[tri]
    code = np.where(corner[:, 1] == corner[:, 2], corner[:, 1], corner[:, 0])        # what two corners say
    pairs, index = np.unique(np.stack([tri.ravel(), np.repeat(code, 3)], 1), axis=0, return_inverse=True)
    uv = np.full((len(pairs), 2), 20.0)
    for i, page in enumerate(maps):
        m = pairs[:, 1] == i
        uv[m] = page[pairs[m, 0]]
    painted = (pairs[:, 1] < len(maps))[:, None]
    out = {k: mesh[k][pairs[:, 0]] for k in ("pos", "normal", "color")}
    out["color"] = np.where(painted, np.repeat(mesh["shade"][pairs[:, 0]][:, None], 3, 1), out["color"])
    w = mesh["weight"][pairs[:, 0]]
    top = np.argsort(-w, axis=1)[:, :4]
    w = np.take_along_axis(w, top, 1)
    out.update(joints=top, weights=w / w.sum(axis=1, keepdims=True), uv=uv / SHEET, tri=index.reshape(-1, 3))
    return out


def _split(mesh, which):
    """Cut the chosen triangles in four."""
    tri = mesh["tri"]
    a, b, c = tri[which].T
    edge, index = np.unique(np.sort(np.concatenate([np.stack(e, 1) for e in ((a, b), (b, c), (c, a))]), axis=1), axis=0, return_inverse=True)
    ab, bc, ca = (index.ravel() + len(mesh["pos"])).reshape(3, -1)
    out = {k: np.concatenate([q, (q[edge[:, 0]] + q[edge[:, 1]]) / 2]) for k, q in mesh.items() if k not in ("tri", "joints", "weights")}
    out["tri"] = np.concatenate([tri[~which], *(np.stack(t, 1) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)))])
    return out


def _pages(mesh, names, frames):
    """Place of every vertex on each part of the page, and which part is its own."""
    v, tri, weight = mesh["pos"], mesh["tri"], mesh["weight"].T
    local = {n: (v - np.array(frames[n]["p"])) @ np.array([frames[n][k] for k in "xyz"]).T for n in names}
    at = lambda table, y, k: np.interp(y, table[:, 0], table[:, k])
    maps = {}
    along = {"pelvis": 0.0}
    along["belly"] = np.linalg.norm(np.subtract(frames["belly"]["p"], frames["pelvis"]["p"]))
    along["chest"] = along["belly"] + np.linalg.norm(np.subtract(frames["chest"]["p"], frames["belly"]["p"]))
    trunk = list(along)
    w = np.stack([weight[names.index(n)] for n in trunk]) + 1e-9
    w /= w.sum(axis=0)
    x, s, z = (sum(w[i] * (local[n][:, k] + (along[n] if k == 1 else 0)) for i, n in enumerate(trunk)) for k in range(3))
    y = np.interp(s, SPINE[:, 0], SPINE[:, 1])
    for view, (table, sign, depth) in enumerate(((TRUNK_FRONT, 1, -x), (TRUNK_BACK, -1, x))):
        a, b = at(table, y, 1), at(table, y, 2)
        maps["trunk", view] = np.stack([(a + b) / 2 + sign * _spread(np.arctan2(z / 0.155, depth / 0.11)) * (b - a) / 2, y], 1)
    back = {"trunk": x > 0}

    for side, s in (("left", 1), ("right", -1)):
        for bone, length, y0, y1 in ((f"thigh_{side}", 0.42, 930, 1395), (f"shin_{side}", 0.41, 1395, 1790)):
            p = local[bone]
            out = s * np.sign(frames[bone]["z"][2]) * p[:, 2]
            y = y0 + p[:, 1] / length * (y1 - y0)
            for view, (table, mirror, depth) in enumerate(((LEG_FRONT, MIRROR_FRONT, p[:, 0]), (LEG_BACK, MIRROR_BACK, -p[:, 0]))):
                a, b = at(table, y, 1), at(table, y, 2)
                px = (a + b) / 2 + _spread(np.arctan2(out, depth)) * (a - b) / 2
                left_of_page = (s < 0) == (view == 0)            # front: the right leg is on the left; back: the left one
                maps[bone, view] = np.stack([px if left_of_page else mirror - px, y], 1)
            back[bone] = p[:, 0] < 0
        for bone, start in ((f"arm_{side}", 0.0), (f"fore_{side}", 0.29)):
            p = local[bone]
            out = np.sign(np.dot(frames[bone]["z"], (0, 0.3, s))) * p[:, 2]
            t = start + p[:, 1]
            edge = [at(ARM, t, k) for k in (1, 2, 3, 4)]
            for view, depth in enumerate((-p[:, 0], p[:, 0])):
                q = _spread(np.arctan2(out, depth))
                px, y = (edge[0] + edge[2]) / 2 + q * (edge[0] - edge[2]) / 2, (edge[1] + edge[3]) / 2 + q * (edge[1] - edge[3]) / 2
                left_of_page = (s < 0) == (view == 0)
                if view:
                    px = px + ARM_BACK_X
                maps[bone, view] = np.stack([px if left_of_page else (MIRROR_BACK if view else MIRROR_FRONT) - px, y], 1)
            back[bone] = p[:, 0] > 0

    # neck, gloves, boots and shin guards keep their own colour
    plain = weight[names.index("neck")] > 0.5
    for side in ("left", "right"):
        for bone, limit in ((f"shin_{side}", 0.215), (f"fore_{side}", 0.135)):
            plain |= (weight[names.index(bone)] > 0.5) & (local[bone][:, 1] > limit + (0.25 * -local[bone][:, 0] if bone[0] == "s" else 0))
        for bone in (f"foot_{side}", f"hand_{side}"):
            plain |= weight[names.index(bone)] > 0.4

    group = [n if n not in trunk else "trunk" for n in names]
    keys = [k for k in back]
    part = np.stack([sum(weight[i] for i, g in enumerate(group) if g == k) for k in keys]).argmax(axis=0)
    behind = np.stack([back[k] for k in keys])[part, np.arange(len(v))]
    pages = [maps[k, view] for k in keys for view in (0, 1)]
    return pages, np.where(plain, len(pages), 2 * part + behind), tri


# ---------- helmet ----------
def _photo(path, outline, visor=None):
    a = np.asarray(Image.open(path).convert("RGB"), float)
    mask = Image.new("1", (a.shape[1], a.shape[0]))
    ImageDraw.Draw(mask).polygon(outline, fill=1)
    if visor:                                  # the model has its own: paint goes on under it
        ImageDraw.Draw(mask).polygon(visor, fill=0)
        ImageDraw.Draw(mask).line(visor + visor[:1], fill=0, width=30, joint="curve")        # its rubber too
    return a, np.asarray(mask)


def _sampler(a, inside):
    """Colour at any place; outside the paint, the paint mirrored on its edge."""
    near = distance_transform_edt(~inside, return_distances=False, return_indices=True)
    here = np.indices(inside.shape)
    mirror = [np.clip(2 * near[k] - here[k], 0, inside.shape[k] - 1) for k in (0, 1)]
    a = np.where(inside[tuple(mirror)][..., None], a[tuple(mirror)], a[tuple(near)])
    f = RegularGridInterpolator((np.arange(a.shape[0]), np.arange(a.shape[1])), a, bounds_error=False, fill_value=None)
    return lambda px, py: f(np.stack([np.clip(py, 0, a.shape[0] - 1), np.clip(px, 0, a.shape[1] - 1)], -1))


LEFT = [(590, 594), (700, 598), (800, 611), (900, 631), (968, 652), (958, 720), (953, 790), (978, 880), (1015, 985), (950, 1035), (870, 1105), (790, 1225), (720, 1365), (630, 1515), (550, 1645), (488, 1735), (440, 1710), (335, 1640), (300, 1570), (270, 1565), (102, 1140), (98, 1000), (112, 920), (157, 835), (206, 766), (285, 706), (384, 646), (482, 606)]
RIGHT = [(530, 468), (640, 478), (760, 508), (880, 538), (955, 597), (1054, 667), (1123, 746), (1182, 835), (1227, 923), (1251, 1000), (1246, 1120), (1231, 1230), (1206, 1318), (1172, 1392), (878, 1702), (800, 1718), (640, 1780), (572, 1780), (508, 1732), (438, 1635), (358, 1495), (278, 1305), (208, 1175), (163, 1078), (160, 962), (200, 872), (224, 790), (224, 620), (248, 525), (296, 478), (400, 466)]
BACK = [(540, 172), (640, 188), (756, 238), (875, 308), (972, 396), (1032, 504), (1060, 650), (1070, 800), (1070, 930), (1040, 1070), (990, 1190), (942, 1285), (870, 1290), (800, 1265), (320, 1265), (200, 1300), (112, 1195), (68, 1080), (20, 980), (20, 700), (58, 484), (138, 355), (256, 257), (404, 198)]
LEFT_VISOR = [(75, 1130), (290, 1015), (400, 810), (470, 760), (560, 760), (610, 800), (610, 900), (590, 1010), (545, 1160), (470, 1310), (330, 1510), (270, 1590), (80, 1200)]
RIGHT_VISOR = [(515, 1040), (550, 985), (640, 965), (720, 1020), (780, 1130), (830, 1260), (930, 1370), (1080, 1420), (1190, 1380), (1190, 1420), (890, 1725), (760, 1715), (680, 1660), (600, 1540), (540, 1380), (510, 1200)]
# (forwards, up) in metres of the same places of the helmet on the photo of the right side
RIGHT_AT = [((652, 1092), (-0.04, 0.048)), ((667, 1460), (0.042, 0.011)), ((1180, 1390), (0.086, 0.094)), ((870, 1712), (0.156, -0.027)), ((570, 985), (-0.068, 0.044)),
            ((575, 1515), (0.034, -0.0205)), ((520, 1130), (-0.055, 0.010)), ((600, 1795), (0.11, -0.12)), ((130, 950), (-0.096, -0.122)), ((235, 500), (-0.163, -0.038)), ((700, 1690), (0.130, -0.034))]


def height_to_v(y):
    return 0.5 + np.arcsin(np.clip(y / 0.1272, -1, 1)) / np.pi


# The strokes of the top on each side photo, from the nape to the visor: next to the middle
# of the helmet (its outline) and on the side (over the name or the dog, then along the visor).
TOP_RIGHT = [(760, 525), (900, 580), (1020, 655), (1105, 765), (1140, 900), (1155, 1060), (1180, 1240), (1140, 1395)], [(640, 560), (700, 680), (745, 800), (775, 930), (800, 1050), (830, 1170), (865, 1275), (930, 1350)]
TOP_LEFT = [(690, 608), (590, 606), (480, 622), (380, 662), (285, 730), (197, 835), (137, 960), (115, 1095)], [(655, 725), (600, 742), (530, 735), (455, 742), (385, 800), (330, 890), (270, 985), (180, 1065)]


def _strokes(photo, curves, ahead, up, left):
    """The side photos see the top edge-on and would smear it: its strokes are straightened
    and laid from back to front, side by side."""
    way = np.degrees(np.arctan2(ahead, up - 0.02))
    s, t = np.clip((way + 52) / (62 + 52), 0, 1), np.clip(np.abs(left) / 0.108, 0, 1)
    middle, side = (np.array(c, float) for c in curves)
    at = np.linspace(0, 1, len(middle))
    line = lambda c, k: PchipInterpolator(at, c[:, k])(s)
    return photo(*(line(middle, k) * (1 - t) + line(side, k) * t for k in (0, 1)))


def helmet_texture(folder, point, normal, size=(2048, 1024)):
    """Unrolled helmet: turn across (back at both ends, front in the middle), height up."""
    folder = Path(folder)
    turn = (np.arange(size[0]) + 0.5) / size[0] * 2 * np.pi - np.pi
    v = 1 - (np.arange(size[1]) + 0.5) / size[1]
    y = np.clip(0.1272 * np.sin((v - 0.5) * np.pi), -0.1215, 0.12698)
    yy, tt = np.meshgrid(y, turn, indexing="ij")
    p, n = point(yy, tt), normal(yy, tt)
    # the side photos see round to 25 degrees from the back, where the back one is needed:
    # what is behind the visor is squeezed forwards so number, name and dog stay whole
    from_back = np.degrees(np.pi - np.abs(tt))
    seen = np.radians(np.interp(from_back, (0, 20, 37, 64, 70, 180), (0, 8, 24, 60, 70, 180)))
    q = point(yy, (np.pi - seen) * np.sign(tt))
    ahead, up, left = -q[..., 0], q[..., 1], q[..., 2]

    side_l = _sampler(*_photo(folder / "casco1.2.jpeg", LEFT, LEFT_VISOR))
    a, b = ahead * 3700 + 553, (up + 0.122) * 3260 - 1444
    img_l = side_l(-0.582 * a - 0.813 * b, 0.813 * a - 0.582 * b)
    fit = ProjectiveTransform.from_estimate(np.array([q for _, q in RIGHT_AT]), np.array([q for q, _ in RIGHT_AT], float))
    q = fit(np.stack([ahead.ravel(), up.ravel()], 1)).reshape(*ahead.shape, 2)
    side_r = _sampler(*_photo(folder / "casco1.1.jpeg", RIGHT, RIGHT_VISOR))

    img_r = side_r(q[..., 0], q[..., 1])
    top = np.clip((p[..., 1] - 0.073) / 0.004, 0, 1)[..., None]
    img_l = img_l * (1 - top) + _strokes(side_l, TOP_LEFT, -p[..., 0], p[..., 1], p[..., 2]) * top
    img_r = img_r * (1 - top) + _strokes(side_r, TOP_RIGHT, -p[..., 0], p[..., 1], p[..., 2]) * top

    a, inside = _photo(folder / "casco1.jpeg", BACK)
    white = np.array([np.percentile(a[r][inside[r]], 88, axis=0) if inside[r].sum() > 50 else (np.nan,) * 3 for r in range(a.shape[0])])
    ok = ~np.isnan(white[:, 0])
    white = np.stack([gaussian_filter1d(np.interp(np.arange(len(white)), np.flatnonzero(ok), white[ok, k]), 14) for k in range(3)], 1)
    white = np.where((np.arange(len(white)) > 800)[:, None], np.maximum(white, 110), np.maximum(white, 215))
    a = np.clip(a * (238 / white)[:, None, :], 0, 255)
    img_b = _sampler(a, inside)(545 - p[..., 2] * 6200, np.interp(-up, (-0.127, 0.030, 0.115), (165, 838, 1290)))

    w_b = np.clip((37 - from_back) / 5, 0, 1) * np.clip((n[..., 0] - 0.4) / 0.2, 0, 1) * np.clip((0.118 - up) / 0.02, 0, 1)
    w_l = np.clip(0.5 + left / 0.004, 0, 1)
    side = img_l * w_l[..., None] + img_r * (1 - w_l[..., None])
    out = side * (1 - w_b[..., None]) + img_b * w_b[..., None]
    # no photo of the front: the chin bar is white there
    chin = np.clip((ahead - 0.118) / 0.014, 0, 1) * np.clip((0.0 - up) / 0.01, 0, 1)
    out = out * (1 - chin[..., None]) + 236 * chin[..., None]
    out = np.clip(out * 1.04, 0, 255).astype(np.uint8)
    out[v < 0.07] = 255                        # plain strip for what keeps its own colour
    return Image.fromarray(out)
