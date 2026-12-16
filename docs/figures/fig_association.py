"""Schematic of object-to-student association (paper Fig. 3), drawn instead of a real CCTV frame.

Geometry follows Section IV-D: nearest wrist (eqs. 1-2), reach radius max(40, 0.6 s) (eq. 3).
Run: ai/.venv/Scripts/python.exe docs/figures/fig_association.py  -> fig_association.png beside this file
"""
from math import dist
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 7, "mathtext.fontset": "stix"})

# keypoints in image pixels (y grows downwards)
A = {"head": (190, 92), "ls": (155, 140), "rs": (225, 140), "le": (146, 200), "re": (236, 200),
     "lw": (184, 238), "rw": (214, 236), "lh": (167, 268), "rh": (213, 268)}
B = {"head": (440, 92), "ls": (405, 140), "rs": (475, 140), "le": (396, 200), "re": (486, 200),
     "lw": (420, 242), "rw": (478, 238), "lh": (417, 268), "rh": (463, 268)}
BONES = [("ls", "rs"), ("ls", "le"), ("le", "lw"), ("rs", "re"), ("re", "rw"), ("ls", "lh"), ("rs", "rh"), ("lh", "rh")]
phone_c, calc_c = (200, 229), (548, 262)

s_a = dist(A["ls"], A["rs"])
r_a = max(40, 0.6 * s_a)
d1 = min(dist(phone_c, A[k]) for k in ("lw", "rw"))
d2 = min(dist(phone_c, B[k]) for k in ("lw", "rw"))
r_b = max(40, 0.6 * dist(B["ls"], B["rs"]))
assert d1 <= r_a < d2, "phone must be in hand for student A"                      # in hand -> HIGH
assert min(dist(calc_c, B[k]) for k in ("lw", "rw")) > r_b, "calculator must be at desk"  # at desk -> MEDIUM

fig, ax = plt.subplots(figsize=(3.45, 2.05), dpi=600)
ax.set_xlim(85, 625); ax.set_ylim(330, 30); ax.set_aspect("equal"); ax.axis("off")

ax.add_patch(Rectangle((95, 252), 520, 34, fc="#e8e0d0", ec="#8a7a60", lw=0.6, zorder=0))  # shared bench
ax.text(318, 281, "shared bench", ha="center", va="bottom", fontsize=6, color="#6b5d45")

for kp, track in ((A, 12), (B, 13)):
    xs = [p[0] for p in kp.values()]; ys = [p[1] for p in kp.values()]
    x0, y0, x1, y1 = min(xs) - 22, min(ys) - 32, max(xs) + 22, max(ys) + 10
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="#555", lw=0.6, ls=(0, (4, 2))))
    ax.text(x0 + 2, y0 - 4, f"student, track {track}", fontsize=6.5, color="#333")
    ax.add_patch(Circle(kp["head"], 24, fc="#d9d9d9", ec="#666", lw=0.6))
    torso = [kp["ls"], kp["rs"], kp["rh"], kp["lh"]]
    ax.fill(*zip(*torso), fc="#eeeeee", ec="#999", lw=0.6, zorder=1)
    ax.plot(*zip((kp["head"][0], kp["head"][1] + 24), ((kp["ls"][0] + kp["rs"][0]) / 2, kp["ls"][1])), color="#777", lw=1.0, zorder=1)
    for a, b in BONES:
        if (a, b) in (("ls", "rs"), ("ls", "lh"), ("rs", "rh"), ("lh", "rh")):
            continue  # drawn as the torso shape
        ax.plot(*zip(kp[a], kp[b]), color="#555", lw=1.1, solid_capstyle="round", zorder=2)
    for k, p in kp.items():
        if k == "head":
            continue
        wrist = k.endswith("w")
        ax.plot(*p, "o", ms=3.2 if wrist else 2.0, mfc="#1f5fbf" if wrist else "#555", mec="white", mew=0.3, zorder=3)

# reach radius around student A's nearest wrist, shoulder width s
ax.add_patch(Circle(A["rw"], r_a, fill=False, ec="#1f5fbf", lw=0.6, ls=(0, (1, 1.2))))
ax.annotate("", xy=(A["rw"][0] + r_a * 0.707, A["rw"][1] - r_a * 0.707), xytext=A["rw"],
            arrowprops=dict(arrowstyle="->", lw=0.5, color="#1f5fbf"), zorder=4)
ax.text(262, 168, "reach radius\n" + r"$r=\max(40,\,0.6s)$", color="#1f5fbf", fontsize=6, linespacing=1.3)
ax.annotate("", xy=(A["ls"][0], 129), xytext=(A["rs"][0], 129), arrowprops=dict(arrowstyle="<->", lw=0.5, color="#333"))
ax.text(A["rs"][0] + 4, 131, r"$s$", fontsize=7.5, va="center")

# distances from the phone centre to the nearest wrist of each student
nearest_b = min((B["lw"], B["rw"]), key=lambda w: dist(phone_c, w))
ax.plot(*zip(phone_c, nearest_b), color="#999", lw=0.6, ls=(0, (3, 2)))
ax.text(312, 222, r"$d_2$", fontsize=7.5, color="#666")
ax.text(196, 214, r"$d_1$", fontsize=7.5, color="#1f5fbf", ha="center")

# objects
ax.add_patch(FancyBboxPatch((phone_c[0] - 9, phone_c[1] - 6), 18, 12, boxstyle="round,pad=0,rounding_size=2",
                            fc="#222", ec="#c00000", lw=1.2, zorder=5))
ax.plot(*phone_c, "+", color="white", ms=3, mew=0.6)
ax.text(97, 308, "phone 0.68 → in hand, HIGH\n(nearest wrist, $d_1<d_2$, within $r$)",
        fontsize=6.3, color="#c00000", va="center")
ax.add_patch(Rectangle((calc_c[0] - 9, calc_c[1] - 7), 18, 14, fc="#bbb", ec="#d97a00", lw=1.2))
ax.text(613, 308, "calculator 0.71 → at desk, MEDIUM\n(no wrist within $r$)",
        fontsize=6.3, color="#b36200", va="center", ha="right")

fig.savefig(Path(__file__).with_name("fig_association.png"), dpi=600, bbox_inches="tight", pad_inches=0.02)
print(f"s={s_a:.0f} r={r_a:.0f} d1={d1:.0f} d2={d2:.0f}")
