"""Analysis for the six added exercises (Sit to Stand, Mini Squats, Single Leg Stand,
Side Leg Raise, Marching in Place, Back Leg Raise). Existing exercises keep their original logic in app.py."""
import math, time
import numpy as np

SIDES = {"left": (5, 11, 13, 15), "right": (6, 12, 14, 16)}   # shoulder, hip, knee, ankle (COCO)

def ang3(a, b, c):
    v1, v2 = np.asarray(a) - np.asarray(b), np.asarray(c) - np.asarray(b)
    cos = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-6)
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))))

def _mid(kp, conf, ids):
    p = [kp[i] for i in ids if conf[i] > .4]
    return np.mean(p, axis=0) if p else None

def lean_deg(kp, conf):
    s, h = _mid(kp, conf, (5, 6)), _mid(kp, conf, (11, 12))
    if s is None or h is None: return None
    return math.degrees(math.atan2(abs(s[0] - h[0]), abs(s[1] - h[1]) + 1e-6))

def facing(kp, conf, s):
    ears = [kp[i][0] for i in (3, 4) if conf[i] > .3]
    if conf[0] > .4 and ears: s["facing"] = 1 if kp[0][0] > np.mean(ears) else -1
    return s.get("facing", 1)

def _angles(ex, kp, conf, s):
    m, out = ex["metric"], {}
    f = facing(kp, conf, s) if m == "hipext" else 1
    for side, (sh, hp, kn, an) in SIDES.items():
        if m == "knee" and min(conf[hp], conf[kn], conf[an]) > .4: out[side] = ang3(kp[hp], kp[kn], kp[an])
        elif m == "hip" and min(conf[sh], conf[hp], conf[kn]) > .4: out[side] = ang3(kp[sh], kp[hp], kp[kn])
        elif m in ("abd", "hipext") and min(conf[hp], conf[an]) > .4:
            dx, dy = kp[an] - kp[hp]
            if dy <= 0: continue
            out[side] = math.degrees(math.atan2(abs(dx), dy)) if m == "abd" else 180 + math.degrees(math.atan2(dx * f, dy))
    return out

def _result(s, ex, angles, cur, fb, now):
    s["series"].append([round(now - s["t0"], 1), round(cur, 1)])
    s["min"], s["max"] = min(s["min"], cur), max(s["max"], cur)
    return dict(found=True, angles=angles, current=round(cur, 1), reps=s["reps"], good=s["good"],
                feedback=fb, stage="up" if s["stage"] == "rest" else "down")

def analyze(s, ex, kp, conf, w, h, now=None):
    now = now or time.time()
    if ex["kind"] == "hold": return _hold(s, ex, kp, conf, now)
    angles = _angles(ex, kp, conf, s)
    if not angles: return dict(found=False, feedback="Legs not clearly visible")
    pick = max if ex["direction"] == "ext" else min
    cur = pick(angles.values()) if ex["side"] == "both" else angles.get(ex["side"])
    if cur is None: return dict(found=False, feedback=f"{ex['side']} leg not visible")
    kind, form, ln = ex["kind"], None, lean_deg(kp, conf)
    lim = {"squat": 35, "march": 20, "back": 20, "side": 12}.get(kind)
    if lim and ln is not None and ln > lim: form = "Keep your body upright, don't lean"
    if kind == "squat" and cur < 85: form = "Too deep - rise slightly to protect your knee"
    if kind == "back":
        mv = min(angles, key=angles.get); _, hp, kn, an = SIDES[mv]
        if min(conf[hp], conf[kn], conf[an]) > .4 and ang3(kp[hp], kp[kn], kp[an]) < 150: form = "Keep your knee straight"
    start, target = ex["start_angle"], ex["target_angle"]
    req, sign = abs(start - target), (1 if ex["direction"] == "ext" else -1)
    moved, leave, back = sign * (cur - start), max(.3 * req, 6), max(.15 * req, 3)
    fb = "Good, keep going"
    if s["stage"] == "rest":
        if moved > leave: s.update(stage="moved", peak=moved, rep_bad=None)
    else:
        s["peak"] = max(s["peak"], moved)
        if form and not s["rep_bad"]: s["rep_bad"] = form
        if moved < back:
            s["reps"] += 1
            reached = s["peak"] >= req - 3
            if reached and not s["rep_bad"]: s["good"] += 1; fb = "Perfect rep!"
            elif not reached:
                fb = f"Rep too shallow - reach {int(target)}° (you reached {int(start + sign * s['peak'])}°)"
            else: fb = f"Rep not correct: {s['rep_bad']}"
            s.update(stage="rest", peak=0.0, rep_bad=None)
    if form and fb == "Good, keep going": fb = form
    return _result(s, ex, angles, cur, fb, now)

def _hold(s, ex, kp, conf, now):
    need = float(ex["target_angle"])             # hold time in seconds
    if min(conf[11], conf[12], conf[15], conf[16]) < .4:
        return dict(found=False, feedback="Both hips and ankles must be visible")
    sup, lift_side = ("left", "right") if kp[15][1] > kp[16][1] else ("right", "left")
    sh, hp, kn, an = SIDES[sup]; lan = SIDES[lift_side][3]
    leg = max(float(np.linalg.norm(kp[hp] - kp[an])), 1.0)
    lifted = (kp[an][1] - kp[lan][1]) / leg > .12
    dt = min(max(now - s["last_t"], 0), 1.0); s["last_t"] = now
    cur = ang3(kp[hp], kp[kn], kp[an]) if min(conf[hp], conf[kn], conf[an]) > .4 else 180.0
    form, ln = None, lean_deg(kp, conf)
    if lifted:
        if abs(kp[11][1] - kp[12][1]) / leg > .10: form = "Keep your hips level"
        elif ln is not None and ln > 12: form = "Don't lean to the side"
        elif cur < 150: form = "Straighten your standing knee"
    if s["wait_down"]:
        fb = "Perfect hold! Lower your foot slowly"
        if not lifted: s["wait_down"] = False
    elif lifted:
        if form: fb = form
        else:
            s["hold_t"] += dt; fb = f"Holding… {int(s['hold_t'])} s of {int(need)} s"
        if s["hold_t"] >= need:
            s["reps"] += 1; s["good"] += 1; s["hold_t"] = 0.0; s["wait_down"] = True; fb = "Perfect hold! Lower your foot slowly"
    else:
        if s["hold_t"] >= 2:
            s["reps"] += 1; fb = f"Rep too short - hold for {int(need)} s (you held {int(s['hold_t'])} s)"
        else: fb = "Lift one foot slightly off the floor"
        s["hold_t"] = 0.0
    s["stage"] = "moved" if lifted else "rest"
    return _result(s, ex, {}, cur, fb, now)
