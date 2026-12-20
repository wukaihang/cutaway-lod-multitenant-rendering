"""Portable shared render requests. No GPU or experimental data imports."""
import math
from collections import Counter

QUALITY = {"high": 2, "medium": 4, "low": 8}
ACTIONS = ("orbit", "zoom", "sweep")
# Scene, interaction, budget tier, trajectory stride.
SESSIONS = (
    ("full", "orbit", "medium", 3),
    ("D1", "sweep", "high", 1),
    ("D2", "zoom", "high", 1),
    ("D3", "orbit", "medium", 1),
    ("full", "sweep", "high", 1),
    ("D1", "orbit", "low", 4),
)


def render_task(scene, seed, frame, mode, divisor):
    if scene not in {"D1", "D2", "D3", "full"} or not 0 <= frame < 900:
        raise ValueError("Invalid scene or camera frame")
    quality = next((q for q, d in QUALITY.items() if d == divisor), None)
    if quality is None:
        raise ValueError("Unknown budget")
    return dict(scene=scene, seed=seed, frame=frame, action=ACTIONS[frame//300],
                mode=mode, quality=quality, divisor=divisor)


def trace(args):
    count = math.ceil(args.rate * args.seconds)
    rows = []
    for rid in range(count):
        step, sid = divmod(rid, args.sessions)
        scene = args.scene
        divisor = getattr(args, "divisor", 4)
        if scene == "six":
            scene, action, tier, stride = SESSIONS[sid % len(SESSIONS)]
            frame = 300*ACTIONS.index(action) + (step*stride) % 300
            divisor = QUALITY[tier]
        else:
            if scene == "hotspot":
                # Rotate heavy sessions while changing the heavy fraction 25/75/25%.
                phase = min(2, 3*rid//count)
                scene = "full" if (sid+phase)%4 < (1,3,1)[phase] else "D1"
            elif scene == "mixed":
                scene = "full" if (sid + int(2*rid/count)) % 2 else "D1"
            frame = (step + sid*37) % 900
        task = render_task(scene, args.seed, frame, getattr(args, "mode", "FLAT"), divisor)
        rows.append(dict(id=rid, sid=sid, offset_ns=round(rid*10**9/args.rate), **task))
    return rows


def coverage(rows):
    return dict(Counter(f"{r['scene']}/{r['action']}/{r['quality']}" for r in rows))


def cost_key(row):
    return f"{row['scene']}/{row['mode']}/{row['divisor']}/{row['action']}"
