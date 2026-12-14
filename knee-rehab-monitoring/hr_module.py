"""Camera-based heart rate (rPPG) module: face/ROI extraction, measurement API, screening, DB, report.
Independent of the YOLO pose pipeline; registered into the Flask app as a blueprint."""
import json, math, sqlite3, time
from collections import Counter
from contextlib import closing
import cv2, numpy as np
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session
import rppg

hr_bp = Blueprint("hr", __name__)
CFG = dict(seconds=45, min_seconds=30, min_valid=.75, min_fps=15, min_quality=.40, agree_q=.30, max_diff=8.0,
           max_motion=.25, move_thr=.05, dark=60, bright=235, pre_max_age_min=30,
           pre_required=False)    # True = patients must record a pre-exercise HR before every session
MSG = dict(
    pre_ok="Pre-exercise heart rate recorded. Exercise may proceed according to the rehabilitation protocol.",
    outside="Heart rate reading is outside the configured screening range. Please rest and consult your physiotherapist before proceeding.",
    hold="Exercise on hold: heart rate reading is outside the configured screening range. Please rest and consult your physiotherapist before proceeding.",
    post_ok="Post-exercise heart rate recorded.",
    low_quality="Unable to detect heart rate. Please sit still and try again.",
    unstable="Unable to detect heart rate. Please sit still and try again.",
    face_not_detected="Face not detected. Face the camera and keep your face inside the preview.",
    multiple_faces="More than one face detected. Only the patient should be in front of the camera.",
    poor_lighting="Lighting is poor. Face a window or lamp so your face is evenly lit.",
    head_movement="Too much head movement. Please sit still and try again.",
    insufficient_duration="The measurement was too short. Stay in front of the camera for the full time.",
    low_fps="Camera frame rate is too low. Close other apps that use the camera and try again.",
    interrupted="Measurement interrupted. Please try again.",
    webcam_error="Webcam unavailable or disconnected. Allow camera access and check the camera.",
    interference="Changing or flickering room light is disturbing the measurement. Use steady light on your face (avoid flickering LED/tube lights) and try again.",
    storage_error="The measurement could not be saved. Please try again.")
BUF = {}

# ---------- DB ----------
def init_hr_db(path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS hr_sessions(id INTEGER PRIMARY KEY, patient_id INT, session_id INT, exercise_id INT,
        exercise_name TEXT, phase TEXT, pre_bpm REAL, pre_ts TEXT, pre_quality REAL, pre_status TEXT,
        post_bpm REAL, post_ts TEXT, post_quality REAL, post_status TEXT, ex_done_at REAL, elapsed_s REAL,
        hr_diff REAL, completion TEXT, created REAL, reviewed_at TEXT);
    CREATE TABLE IF NOT EXISTS hr_attempts(id INTEGER PRIMARY KEY, hr_id INT, patient_id INT, stage TEXT,
        ts TEXT, status TEXT, quality REAL, bpm REAL, message TEXT);""")
    for t, col in (("users", "hr_min REAL"), ("users", "hr_max REAL"), ("sessions", "errors TEXT")):
        try: c.execute(f"ALTER TABLE {t} ADD COLUMN {col}")
        except sqlite3.OperationalError: pass
    c.commit(); c.close()

def _conn():
    c = sqlite3.connect(current_app.config["DB_PATH"]); c.row_factory = sqlite3.Row; return c
def _uid(): return session.get("uid") if session.get("role") == "patient" else None
def _now(): return time.strftime("%Y-%m-%d %H:%M:%S")
def _latest(c, uid): return c.execute("SELECT * FROM hr_sessions WHERE patient_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
def qlabel(q): return "good" if q >= .6 else "fair" if q >= CFG["min_quality"] else "low (POS and CHROM agree)"
def _log(c, hid, uid, stage, status, q=None, bpm=None, msg=""):
    c.execute("INSERT INTO hr_attempts(hr_id,patient_id,stage,ts,status,quality,bpm,message) VALUES(?,?,?,?,?,?,?,?)",
              (hid, uid, stage, _now(), status, q, bpm, msg))

def _view(r):
    if not r: return None
    side = lambda p: dict(bpm=r[p + "_bpm"], ts=r[p + "_ts"], quality=r[p + "_quality"],
                          label=qlabel(r[p + "_quality"]) if r[p + "_quality"] is not None else None)
    return dict(id=r["id"], phase=r["phase"], exercise=r["exercise_name"], session_id=r["session_id"], pre=side("pre"),
                post=side("post"), pre_status=r["pre_status"], elapsed_s=r["elapsed_s"], diff=r["hr_diff"],
                completion=r["completion"], hold=r["phase"] == "hold")

# ---------- face detection (the browser samples skin/background colour; see static/hr_roi.js) ----------
_CASCADE = None
def detect_faces(frame):
    global _CASCADE
    if _CASCADE is None: _CASCADE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    g = cv2.equalizeHist(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    f = _CASCADE.detectMultiScale(g, 1.1, 5, minSize=(max(40, frame.shape[1] // 8),) * 2)
    return sorted([tuple(int(v) for v in b) for b in f], key=lambda b: -b[2] * b[3])

# ---------- measurement API ----------
@hr_bp.route("/api/hr/status")
def status():
    uid = _uid()
    if not uid: return jsonify(ok=False), 401
    with closing(_conn()) as c:
        r, u = _latest(c, uid), c.execute("SELECT hr_min,hr_max FROM users WHERE id=?", (uid,)).fetchone()
        return jsonify(ok=True, row=_view(r), range=dict(min=u["hr_min"], max=u["hr_max"]), seconds=CFG["seconds"])

@hr_bp.route("/api/hr/start", methods=["POST"])
def start():
    uid = _uid()
    if not uid: return jsonify(ok=False), 401
    d = request.get_json(silent=True) or {}; stage = d.get("stage")
    if stage not in ("pre", "post"): return jsonify(ok=False, message="Invalid request"), 400
    with closing(_conn()) as c:
        old = BUF.pop(uid, None)
        if old: _log(c, None, uid, old["stage"], "interrupted", msg=MSG["interrupted"]); c.commit()
        r = _latest(c, uid)
        if stage == "post" and not (r and r["phase"] == "done"):
            return jsonify(ok=False, message="Finish an exercise first, then measure your post-exercise heart rate."), 400
    BUF[uid] = dict(stage=stage, ex_id=d.get("exercise_id"), t=[], rgb=[], ref=[], total=0, valid=0, fails=Counter(), move=0,
                    box_total=0, prev=None, box=None, started=time.time(), t0=None, t_last=0.0, live=None, last_live=0.0, recent=[])
    return jsonify(ok=True, seconds=CFG["seconds"])

def _ref(b):
    R = b["ref"]
    if not R or sum(r is not None for r in R) < .9 * len(R): return None
    out, last = [], [1.0, 1.0, 1.0]
    for r in R:
        last = r if r is not None else last; out.append(last)
    return np.array(out, float)

@hr_bp.route("/api/hr/box", methods=["POST"])
def box():
    """Face box (every ~0.3 s). The browser uses it to average skin/background colour at the camera's full frame rate."""
    uid = _uid(); b = BUF.get(uid)
    if not uid: return jsonify(ok=False), 401
    if not b: return jsonify(ok=False, status="interrupted", message=MSG["interrupted"]), 400
    fr = cv2.imdecode(np.frombuffer(request.data, np.uint8), cv2.IMREAD_COLOR)
    if fr is None: return jsonify(ok=False, status="interrupted", message=MSG["interrupted"]), 400
    H, W = fr.shape[:2]; faces = detect_faces(fr); b["box_total"] += 1
    if not faces:
        b["fails"]["face"] += 1; b["prev"] = None
        return jsonify(ok=True, face=False, message=MSG["face_not_detected"], level="red")
    if len(faces) > 1 and faces[1][2] * faces[1][3] > .4 * faces[0][2] * faces[0][3]:
        b["fails"]["multi"] += 1; b["prev"] = None
        return jsonify(ok=True, face=False, message=MSG["multiple_faces"], level="red")
    x, y, w, h = faces[0]; cen = (x + w / 2, y + h / 2)
    moved = b["prev"] is not None and math.hypot(cen[0] - b["prev"][0], cen[1] - b["prev"][1]) / w > CFG["move_thr"]
    b["move"] += int(moved); b["recent"] = (b["recent"] + [int(moved)])[-6:]; b["prev"] = cen
    cur = b["box"]; raw = np.array((x, y, w, h), float)
    if cur is None: b["box"] = tuple(raw)
    elif math.hypot(cen[0] - (cur[0] + cur[2] / 2), cen[1] - (cur[1] + cur[3] / 2)) / cur[2] > .03 or abs(w / cur[2] - 1) > .08:
        b["box"] = tuple(.6 * np.array(cur) + .4 * raw)      # dead-band: ROI stays fixed while the head is still
    bx = b["box"]; msg, level = "Measuring… keep still", "green"
    if sum(b["recent"]) >= 2: msg, level = "Please keep your head still.", "yellow"
    return jsonify(ok=True, face=True, box=[bx[0] / W, bx[1] / H, bx[2] / W, bx[3] / H], message=msg, level=level)

@hr_bp.route("/api/hr/samples", methods=["POST"])
def samples():
    """Batches of [t_ms, R,G,B, bgR,bgG,bgB, luma, valid] measured in the browser at the camera frame rate."""
    uid = _uid(); b = BUF.get(uid)
    if not uid: return jsonify(ok=False), 401
    if not b: return jsonify(ok=False, status="interrupted", message=MSG["interrupted"]), 400
    for s in (request.get_json(silent=True) or {}).get("s", []):
        try:
            t = float(s[0]) / 1000
            if b["t0"] is None: b["t0"] = t
            b["total"] += 1; b["t_last"] = t - b["t0"]
            if not s[8]: b["fails"]["nobox"] += 1; continue
            if s[7] < CFG["dark"] or s[7] > CFG["bright"]: b["fails"]["light"] += 1; continue
            b["t"].append(t - b["t0"]); b["rgb"].append([float(v) for v in s[1:4]])
            b["ref"].append([float(v) for v in s[4:7]] if s[4] is not None else None); b["valid"] += 1
        except (TypeError, ValueError, IndexError): continue
    if len(b["t"]) > 300 and time.time() - b["last_live"] > 2.5:
        b["last_live"] = time.time()
        try: b["live"] = rppg.estimate(b["t"], b["rgb"], ref=_ref(b), halves=False).get("quality")
        except Exception: b["live"] = None
    return jsonify(ok=True, elapsed=b["t_last"], signal=b["live"], label=qlabel(b["live"]) if b["live"] is not None else None)

def _process(b):
    n, f = b["total"], b["fails"]
    if n == 0: return dict(ok=False, status="interrupted")
    if b["valid"] / n < CFG["min_valid"]:
        bad = n - b["valid"]
        st = "poor_lighting" if f["light"] > .5 * bad else "multiple_faces" if f["multi"] > f["face"] else "face_not_detected"
        return dict(ok=False, status=st)
    fps = b["valid"] / max(b["t_last"], 1e-6); diag = dict(fps=round(fps, 1), valid_pct=round(100 * b["valid"] / n))
    if b["t_last"] < CFG["min_seconds"]: return dict(ok=False, status="insufficient_duration", diag=diag)
    if fps < CFG["min_fps"]: return dict(ok=False, status="low_fps", diag=diag)
    if b["move"] / max(b["box_total"] - 1, 1) > CFG["max_motion"]: return dict(ok=False, status="head_movement", diag=diag)
    res = rppg.estimate(b["t"], b["rgb"], ref=_ref(b), min_q=CFG["min_quality"], max_diff=CFG["max_diff"], agree_q=CFG["agree_q"])
    res["diag"] = dict(res.get("diag") or {}, **diag); return res

@hr_bp.route("/api/hr/cancel", methods=["POST"])
def cancel():
    uid = _uid(); b = BUF.pop(uid, None)
    st = (request.get_json(silent=True) or {}).get("status")
    st = st if st in ("interrupted", "webcam_error") else "interrupted"
    if b:
        try:
            with closing(_conn()) as c: _log(c, None, uid, b["stage"], st, msg=MSG[st]); c.commit()
        except sqlite3.Error: pass
    return jsonify(ok=False, status=st, message=MSG[st])

@hr_bp.route("/api/hr/finish", methods=["POST"])
def finish():
    uid = _uid()
    if not uid: return jsonify(ok=False), 401
    b = BUF.pop(uid, None)
    if not b: return jsonify(ok=False, status="interrupted", message=MSG["interrupted"])
    res, stage, ts = _process(b), b["stage"], _now()
    out = dict(ok=res["ok"], status=res["status"], stage=stage, diag=res.get("diag"))
    try:
        with closing(_conn()) as c:
            if not res["ok"]:
                _log(c, None, uid, stage, res["status"], res.get("quality"), None, (MSG.get(res["status"], "") + " " + json.dumps(res.get("diag") or {})))
                c.commit(); out["message"] = MSG.get(res["status"], MSG["low_quality"])
                fps = (res.get("diag") or {}).get("fps")
                if fps and fps < 20: out["message"] += f" Your camera is running at only {fps:.0f} fps (dim light): add more light on your face."
                return jsonify(out)
            bpm, q = round(res["bpm"], 1), round(res["quality"], 2)
            out.update(bpm=bpm, quality=q, label=qlabel(q), method=res["method"])
            if stage == "pre":
                u = c.execute("SELECT hr_min,hr_max FROM users WHERE id=?", (uid,)).fetchone()
                outside = (u["hr_min"] is not None and bpm < u["hr_min"]) or (u["hr_max"] is not None and bpm > u["hr_max"])
                c.execute("UPDATE hr_sessions SET phase='superseded' WHERE patient_id=? AND phase IN ('ready','hold')", (uid,))
                ex = c.execute("SELECT name FROM exercises WHERE id=?", (b["ex_id"],)).fetchone()
                hid = c.execute("INSERT INTO hr_sessions(patient_id,exercise_id,exercise_name,phase,pre_bpm,pre_ts,pre_quality,pre_status,created)"
                                " VALUES(?,?,?,?,?,?,?,?,?)", (uid, b["ex_id"], ex["name"] if ex else None,
                                "hold" if outside else "ready", bpm, ts, q, "success", time.time())).lastrowid
                out.update(screening="outside" if outside else "ok", message=MSG["outside" if outside else "pre_ok"])
            else:
                r = _latest(c, uid)
                if not (r and r["phase"] == "done"):
                    out.update(ok=False, status="interrupted", message=MSG["interrupted"]); return jsonify(out)
                hid = r["id"]; elapsed = round(b["started"] - (r["ex_done_at"] or b["started"]), 1)
                diff = round(bpm - r["pre_bpm"], 1) if r["pre_bpm"] is not None else None
                c.execute("UPDATE hr_sessions SET post_bpm=?,post_ts=?,post_quality=?,post_status='success',elapsed_s=?,hr_diff=?,phase='complete' WHERE id=?",
                          (bpm, ts, q, elapsed, diff, hid))
                out.update(message=MSG["post_ok"], elapsed_s=elapsed, diff=diff)
            _log(c, hid, uid, stage, "success", q, bpm, out["message"] + " " + json.dumps(res.get("diag") or {})); c.commit()
    except sqlite3.Error:
        return jsonify(ok=False, status="storage_error", stage=stage, message=MSG["storage_error"])
    return jsonify(out)

# ---------- hooks used by the exercise start / finish routes ----------
def hr_on_start(path, uid, ex_id):
    with closing(sqlite3.connect(path)) as c:
        c.row_factory = sqlite3.Row; r = _latest(c, uid); now = time.time()
        if r and r["phase"] == "hold": return False, MSG["hold"]
        if r and r["phase"] == "ready":
            if r["reviewed_at"] or now - (r["created"] or 0) < CFG["pre_max_age_min"] * 60:
                ex = c.execute("SELECT name FROM exercises WHERE id=?", (ex_id,)).fetchone()
                c.execute("UPDATE hr_sessions SET exercise_id=?,exercise_name=? WHERE id=?", (ex_id, ex["name"] if ex else None, r["id"]))
                c.commit(); return True, ""
            c.execute("UPDATE hr_sessions SET phase='expired' WHERE id=?", (r["id"],))
        if CFG["pre_required"]: c.commit(); return False, "Please measure your pre-exercise heart rate before starting."
        ex = c.execute("SELECT name FROM exercises WHERE id=?", (ex_id,)).fetchone()
        c.execute("INSERT INTO hr_sessions(patient_id,exercise_id,exercise_name,phase,pre_status,created) VALUES(?,?,?,'ready','not_measured',?)",
                  (uid, ex_id, ex["name"] if ex else None, now))
        c.commit(); return True, ""

def hr_on_finish(path, uid, sid, ex_id, ex_name, reps):
    try:
        with closing(sqlite3.connect(path)) as c:
            c.row_factory = sqlite3.Row; r = _latest(c, uid); comp = "completed" if reps > 0 else "no_reps_recorded"
            if r and r["phase"] == "ready" and r["session_id"] is None:
                c.execute("UPDATE hr_sessions SET phase='done',session_id=?,exercise_id=?,exercise_name=?,ex_done_at=?,completion=? WHERE id=?",
                          (sid, ex_id, ex_name, time.time(), comp, r["id"]))
            else:
                c.execute("INSERT INTO hr_sessions(patient_id,session_id,exercise_id,exercise_name,phase,pre_status,ex_done_at,completion,created) VALUES(?,?,?,?,'done','not_measured',?,?,?)",
                          (uid, sid, ex_id, ex_name, time.time(), comp, time.time()))
            c.commit(); return _view(_latest(c, uid))
    except sqlite3.Error:
        return None

# ---------- doctor actions + report ----------
def _doctor(): return session.get("role") == "doctor"

@hr_bp.route("/admin/hr_review/<int:hid>", methods=["POST"])
def review(hid):
    if not _doctor(): return redirect("/")
    with closing(_conn()) as c:
        r = c.execute("SELECT patient_id FROM hr_sessions WHERE id=?", (hid,)).fetchone()
        c.execute("UPDATE hr_sessions SET phase='ready',reviewed_at=? WHERE id=? AND phase='hold'", (_now(), hid)); c.commit()
    return redirect("/admin?pid=%s" % (r["patient_id"] if r else ""))

@hr_bp.route("/admin/hr_range", methods=["POST"])
def set_range():
    if not _doctor(): return redirect("/")
    f = request.form
    def num(k):
        try: v = float(f.get(k, "")); return v if 20 <= v <= 250 else None
        except ValueError: return None
    lo, hi = num("hr_min"), num("hr_max")
    if lo is not None and hi is not None and lo >= hi: lo = hi = None
    with closing(_conn()) as c:
        c.execute("UPDATE users SET hr_min=?,hr_max=? WHERE id=? AND role='patient'", (lo, hi, f.get("patient_id"))); c.commit()
    return redirect("/admin?pid=%s" % f.get("patient_id"))

@hr_bp.route("/report/<int:sid>")
def report(sid):
    if "uid" not in session: return redirect("/")
    with closing(_conn()) as c:
        s = c.execute("SELECT s.*, e.name ename, u.name pname FROM sessions s JOIN exercises e ON e.id=s.exercise_id "
                      "JOIN users u ON u.id=s.patient_id WHERE s.id=?", (sid,)).fetchone()
        if not s or (session["role"] == "patient" and s["patient_id"] != session["uid"]): return redirect("/home")
        h = c.execute("SELECT * FROM hr_sessions WHERE session_id=?", (sid,)).fetchone()
    errs = None
    if s["errors"]:
        errs = {}
        for k, v in json.loads(s["errors"]).items():     # also tidies older sessions saved with "#" placeholders
            k = ("Rep too shallow – target angle not reached" if k.startswith("Rep too shallow") else
                 "Hold too short – target hold time not reached" if k.startswith("Rep too short") else k.replace("#", "").replace("°", "").strip())
            errs[k] = errs.get(k, 0) + v
    acc = int(100 * s["good_reps"] / s["reps"]) if s["reps"] else 0
    with closing(_conn()) as c:      # every heart-rate attempt near this session, including failed ones
        att = c.execute("SELECT * FROM hr_attempts WHERE patient_id=? AND ts BETWEEN datetime(?, '-90 minutes') AND datetime(?, '+90 minutes') ORDER BY id",
                        (s["patient_id"], s["ts"] + ":00", s["ts"] + ":00")).fetchall()
    tries = []
    for a in att:
        txt, _, dj = (a["message"] or "").partition(" {")
        try: dg = json.loads("{" + dj) if dj else {}
        except ValueError: dg = {}
        det = " · ".join(x for x in [dg.get("fps") and f"{dg['fps']} fps", dg.get("pos_bpm") is not None and f"POS {dg['pos_bpm']} / CHROM {dg['chrom_bpm']} BPM",
                                      dg.get("ref_bpm") is not None and f"room-light peak {dg['ref_bpm']} BPM"] if x)
        tries.append(dict(ts=a["ts"], stage=a["stage"], status=a["status"], bpm=a["bpm"], text=txt, det=det))
    back = ("/admin?pid=%s" % s["patient_id"]) if session["role"] == "doctor" else "/patient"
    return render_template("report.html", s=s, h=h, errs=errs, acc=acc, ql=qlabel, tries=tries, back=back)
