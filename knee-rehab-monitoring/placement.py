import math
import numpy as np

SIDES = {"left": (5, 11, 13, 15), "right": (6, 12, 14, 16)}   # shoulder, hip, knee, ankle
FOV_V = math.radians(45)    # assumed webcam vertical field of view (approximate)

def guidance(height, posture="standing"):
    h = float(height); standing = posture != "sitting"
    d = (1.45 if standing else 1.0) * h
    return dict(
        cam_h_cm=round(.285 * h), dist_cm=round(d),
        cam_height=f"Place the camera about {round(.25*h)}–{round(.33*h)} cm above the floor (knee level, ≈{round(.285*h)} cm).",
        distance=f"Start about {d/100:.1f} m from the camera, then adjust until the live check turns green.",
        tilt="Keep the camera upright and level (0° tilt), facing the side of your leg (side-on view).",
        framing="Your whole body from head to feet should be inside the frame." if standing
                else "Your hips, knees and feet should be fully inside the frame.")

def evaluate(kp, conf, w, h, ex, height):
    """Validate camera placement from one YOLO11-pose detection. Height is only an initial reference."""
    sides = [ex["side"]] if ex["side"] in SIDES else list(SIDES)
    side = max(sides, key=lambda s: min(conf[i] for i in SIDES[s][1:]))
    sh, hp, kn, an = SIDES[side]
    checks = []
    add = lambda k, lv, msg: checks.append(dict(key=k, level=lv, msg=msg))
    m = dict(side=side, conf=round(float(min(conf[hp], conf[kn], conf[an])), 2))
    if m["conf"] < 0.5:
        add("keypoints", "red", "Your complete leg is not visible. Adjust your camera.")
        return _finish(checks, m)
    add("keypoints", "green", "Hip and knee keypoints detected successfully.")
    standing = ex.get("posture", "standing") != "sitting"
    inside = all(.03 * w < kp[i][0] < .97 * w and .03 * h < kp[i][1] < .97 * h for i in (hp, kn, an))
    if not inside: add("framing", "red", "Move slightly farther from the camera.")
    elif standing and conf[sh] < .4: add("framing", "yellow", "Move slightly farther so your full body is in view.")
    else: add("framing", "green", "Full leg is inside the frame.")
    d = lambda a, b: float(np.hypot(*(kp[a] - kp[b])))
    thigh, shank = d(hp, kn), d(kn, an); L = (thigh + shank) / h
    leg_cm = .491 * float(height)
    m.update(leg_ratio=round(L, 3), est_distance_m=round(leg_cm / (2 * math.tan(FOV_V / 2) * max(L, 1e-3)) / 100, 2),
             scale_px_per_cm=round((thigh + shank) / leg_cm, 3))
    if L > .58: add("distance", "red" if L > .75 else "yellow", "Move slightly farther from the camera.")
    elif L < .30: add("distance", "red" if L < .2 else "yellow", "Move closer to the camera.")
    else: add("distance", "green", "Distance from the camera is good.")
    ky = kp[kn][1] / h
    if ky > .68: add("height", "yellow", "Lower your camera slightly.")
    elif ky < .32: add("height", "yellow", "Raise your camera slightly.")
    else: add("height", "green", "Camera height is suitable.")
    ratio = thigh / max(shank, 1)
    sep = abs(kp[11][0] - kp[12][0]) / max(thigh, 1) if min(conf[11], conf[12]) > .5 else 0
    if not .7 <= ratio <= 1.4: add("angle", "yellow", "Position your camera at knee level.")
    elif sep > .6 and ex.get("view", "side") == "side": add("angle", "yellow", "Turn side-on so the camera sees the side of your leg.")
    else: add("angle", "green", "Camera angle is suitable for knee analysis.")
    deg = math.degrees(math.atan2(abs(kp[kn][0] - kp[hp][0]), kp[kn][1] - kp[hp][1]))
    m["thigh_deg"] = round(deg, 1)
    if standing and deg >= 30: add("posture", "yellow", "Please stand upright for this exercise.")
    elif not standing and deg <= 55: add("posture", "yellow", "Please sit on a chair with your thigh level.")
    else: add("posture", "green", "Body position is correct for this exercise.")
    return _finish(checks, m)

def _finish(checks, m):
    order = {"red": 2, "yellow": 1, "green": 0}
    level = max((c["level"] for c in checks), key=order.get)
    bad = sorted([c for c in checks if c["level"] != "green"], key=lambda c: -order[c["level"]])
    msg = bad[0]["msg"] if bad else "Camera positioning is correct. You can start your exercise."
    return dict(level=level, message=msg, checks=checks, ready=level == "green", metrics=m)
