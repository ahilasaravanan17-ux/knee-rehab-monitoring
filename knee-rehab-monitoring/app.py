import json, os, sqlite3, time
from functools import wraps
import cv2, numpy as np
from flask import Flask, g, render_template, request, redirect, session, jsonify, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from ultralytics import YOLO
from placement import evaluate, guidance
from exercises_new import analyze
from hr_module import hr_bp, init_hr_db, hr_on_start, hr_on_finish

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")   # set SECRET_KEY before real use
DB = "rehab.db"
app.config["DB_PATH"] = "rehab.db"
app.register_blueprint(hr_bp)
HIDDEN = ("Straight Leg Raise", "Mini Squat")   # removed from lists; DB rows and history are kept
model = YOLO("yolo11n-pose.pt")          # auto-downloads on first run
# COCO keypoints: 5/6 shoulder, 11/12 hip, 13/14 knee, 15/16 ankle (left/right)
SIDES = {"left": (5, 11, 13, 15), "right": (6, 12, 14, 16)}

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d: d.close()

def init_db():
    c = sqlite3.connect(DB)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, username TEXT UNIQUE,
        password TEXT, role TEXT, age INTEGER, condition TEXT);
    CREATE TABLE IF NOT EXISTS exercises(id INTEGER PRIMARY KEY, name TEXT, metric TEXT,
        side TEXT, start_angle REAL, target_angle REAL, tip TEXT);
    CREATE TABLE IF NOT EXISTS assignments(id INTEGER PRIMARY KEY, patient_id INT, exercise_id INT,
        reps INT, notes TEXT);
    CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, patient_id INT, exercise_id INT,
        ts TEXT, reps INT, good_reps INT, min_angle REAL, max_angle REAL, duration REAL, series TEXT);
    """)
    if not c.execute("SELECT 1 FROM users").fetchone():
        c.execute("INSERT INTO users(name,username,password,role) VALUES('Dr. Physio','doctor',?,'doctor')",
                  (generate_password_hash("doctor123"),))
        c.execute("INSERT INTO users(name,username,password,role,age,condition) VALUES('Demo Patient','patient',?,'patient',45,'Post knee replacement')",
                  (generate_password_hash("patient123"),))
        c.executemany("INSERT INTO exercises(name,metric,side,start_angle,target_angle,tip) VALUES(?,?,?,?,?,?)", [
            ("Knee Flexion (Heel Slide)", "knee", "right", 165, 100, "Slide heel towards hip, bend knee slowly, then straighten."),
            ("Mini Squat", "knee", "both", 165, 120, "Feet shoulder-width, bend both knees, keep back straight."),
            ("Straight Leg Raise", "hip", "right", 170, 130, "Keep knee straight and lift the leg slowly."),
            ("Gait Walking", "knee", "both", 165, 135, "Walk side-on to the camera with natural steps."),
        ])
        c.execute("INSERT INTO assignments(patient_id,exercise_id,reps,notes) VALUES(2,1,10,'Pain-free range only')")
        c.execute("INSERT INTO assignments(patient_id,exercise_id,reps,notes) VALUES(2,4,10,'')")
    for col in ("height_cm REAL", "calib_leg_ratio REAL", "calib_distance_m REAL", "calib_scale REAL", "calib_ts TEXT"):
        try: c.execute("ALTER TABLE users ADD COLUMN " + col)
        except sqlite3.OperationalError: pass
    try: c.execute("ALTER TABLE exercises ADD COLUMN posture TEXT")
    except sqlite3.OperationalError: pass
    c.execute("UPDATE exercises SET posture='sitting' WHERE name LIKE 'Knee Flexion%' AND posture IS NULL")
    c.execute("UPDATE exercises SET posture='standing' WHERE posture IS NULL")
    for col in ("kind TEXT", "direction TEXT", "view TEXT"):
        try: c.execute("ALTER TABLE exercises ADD COLUMN " + col)
        except sqlite3.OperationalError: pass
    NEW = [("Sit to Stand", "knee", "both", 95, 160, "Stand up fully from the chair, then sit down slowly.", "sitting", "sts", "ext", "side"),
           ("Mini Squats", "knee", "both", 165, 120, "Bend your knees slightly, keep back straight and heels down.", "standing", "squat", "flex", "side"),
           ("Single Leg Stand", "hold", "both", 0, 10, "Lift one foot slightly and balance for the target time.", "standing", "hold", "flex", "front"),
           ("Side Leg Raise", "abd", "both", 5, 30, "Lift your leg out to the side, toes forward, body upright.", "standing", "side", "ext", "front"),
           ("Marching in Place", "hip", "both", 165, 120, "Lift your knees alternately and stand tall.", "standing", "march", "flex", "side"),
           ("Back Leg Raise", "hipext", "both", 178, 158, "Move the leg straight back, knee straight, body upright.", "standing", "back", "flex", "side")]
    demo = c.execute("SELECT id FROM users WHERE username='patient'").fetchone()
    for t in NEW:   # insert once; assign to the demo patient only when newly added
        if not c.execute("SELECT 1 FROM exercises WHERE name=?", (t[0],)).fetchone():
            eid = c.execute("INSERT INTO exercises(name,metric,side,start_angle,target_angle,tip,posture,kind,direction,view) VALUES(?,?,?,?,?,?,?,?,?,?)", t).lastrowid
            if demo: c.execute("INSERT INTO assignments(patient_id,exercise_id,reps,notes) VALUES(?,?,?,'')", (demo[0], eid, 3 if t[7] == "hold" else 10))
    try: c.execute("ALTER TABLE exercises ADD COLUMN active INTEGER DEFAULT 1")
    except sqlite3.OperationalError: pass
    c.execute("UPDATE exercises SET active = CASE WHEN name IN (%s) THEN 0 ELSE 1 END" % ",".join("?" * len(HIDDEN)), HIDDEN)
    c.commit(); c.close()
    init_hr_db(DB)

def login_required(role=None):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if "uid" not in session: return redirect(url_for("login"))
            if role and session["role"] != role: return redirect(url_for("home"))
            return f(*a, **k)
        return w
    return deco

def angle(a, b, c):
    a, b, c = map(np.array, (a, b, c))
    v1, v2 = a - b, c - b
    cos = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-6)
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))))

# ---------- auth / pages ----------
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    err = None
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE username=?", (request.form["username"],)).fetchone()
        if u and check_password_hash(u["password"], request.form["password"]):
            session.update(uid=u["id"], role=u["role"], name=u["name"])
            return redirect(url_for("home"))
        err = "Invalid username or password"
    return render_template("login.html", err=err)

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("login"))

@app.route("/home")
@login_required()
def home():
    return redirect(url_for("admin" if session["role"] == "doctor" else "patient"))

@app.route("/patient")
@login_required("patient")
def patient():
    d = db()
    user = d.execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
    ex = d.execute("""SELECT e.*, a.reps, a.notes FROM assignments a JOIN exercises e ON e.id=a.exercise_id
                      WHERE a.patient_id=? AND e.active=1""", (session["uid"],)).fetchall()
    return render_template("patient.html", user=user, exercises=[dict(x) for x in ex])

@app.route("/admin")
@login_required("doctor")
def admin():
    d = db()
    patients = d.execute("SELECT * FROM users WHERE role='patient'").fetchall()
    pid = request.args.get("pid", type=int) or (patients[0]["id"] if patients else None)
    sel = sessions = assigned = None
    if pid:
        sel = d.execute("SELECT * FROM users WHERE id=?", (pid,)).fetchone()
        sessions = d.execute("""SELECT s.*, e.name ename FROM sessions s JOIN exercises e ON e.id=s.exercise_id
                                WHERE patient_id=? ORDER BY s.id DESC LIMIT 20""", (pid,)).fetchall()
        assigned = d.execute("""SELECT a.id, e.name, a.reps, a.notes FROM assignments a
                                JOIN exercises e ON e.id=a.exercise_id WHERE patient_id=? AND e.active=1""", (pid,)).fetchall()
    exercises = d.execute("SELECT * FROM exercises WHERE active=1").fetchall()
    hrmap, holds = {}, []
    if pid:
        hrmap = {r["session_id"]: r for r in d.execute("SELECT * FROM hr_sessions WHERE patient_id=? AND session_id IS NOT NULL", (pid,))}
        holds = d.execute("SELECT * FROM hr_sessions WHERE patient_id=? AND phase='hold' ORDER BY id DESC", (pid,)).fetchall()
    return render_template("admin.html", patients=patients, sel=sel, sessions=sessions,
                           assigned=assigned, exercises=exercises, hrmap=hrmap, holds=holds)

@app.route("/admin/assign", methods=["POST"])
@login_required("doctor")
def assign():
    f = request.form
    db().execute("INSERT INTO assignments(patient_id,exercise_id,reps,notes) VALUES(?,?,?,?)",
                 (f["patient_id"], f["exercise_id"], f["reps"], f["notes"]))
    db().commit(); return redirect(url_for("admin", pid=f["patient_id"]))

@app.route("/admin/unassign/<int:aid>/<int:pid>")
@login_required("doctor")
def unassign(aid, pid):
    db().execute("DELETE FROM assignments WHERE id=?", (aid,)); db().commit()
    return redirect(url_for("admin", pid=pid))

@app.route("/admin/add_patient", methods=["POST"])
@login_required("doctor")
def add_patient():
    f = request.form
    try:
        db().execute("INSERT INTO users(name,username,password,role,age,condition) VALUES(?,?,?,'patient',?,?)",
                     (f["name"], f["username"], generate_password_hash(f["password"]), f["age"], f["condition"]))
        db().commit()
    except sqlite3.IntegrityError:
        pass
    return redirect(url_for("admin"))

# ---------- live analysis API ----------
STATE = {}   # per-patient live rep state

@app.route("/api/start", methods=["POST"])
@login_required("patient")
def api_start():
    u = db().execute("SELECT height_cm FROM users WHERE id=?", (session["uid"],)).fetchone()
    cb = CALIB.get(session["uid"])
    if not u["height_cm"]:
        return jsonify(ok=False, error="Please register your height first"), 400
    if not cb or cb["streak"] < 5 or time.time() - cb["ts"] > 10:
        return jsonify(ok=False, error="Camera placement not verified yet"), 400
    m = cb["m"]
    db().execute("UPDATE users SET calib_leg_ratio=?,calib_distance_m=?,calib_scale=?,calib_ts=? WHERE id=?",
                 (m["leg_ratio"], m["est_distance_m"], m["scale_px_per_cm"], time.strftime("%Y-%m-%d %H:%M"), session["uid"]))
    db().commit()
    ok, hmsg = hr_on_start(DB, session["uid"], request.json["exercise_id"])   # heart-rate screening gate
    if not ok: return jsonify(ok=False, error=hmsg), 400
    ex = db().execute("SELECT * FROM exercises WHERE id=?", (request.json["exercise_id"],)).fetchone()
    STATE[session["uid"]] = dict(ex=dict(ex), stage="up", reps=0, good=0, cur_min=999,
                                 t0=time.time(), series=[], min=999, max=0)
    if ex["kind"]:
        STATE[session["uid"]].update(stage="rest", peak=0.0, rep_bad=None, hold_t=0.0, last_t=time.time(), wait_down=False)
    return jsonify(ok=True)

@app.route("/api/frame", methods=["POST"])
@login_required("patient")
def api_frame():
    s = STATE.get(session["uid"])
    if not s: return jsonify(error="not started"), 400
    frame = cv2.imdecode(np.frombuffer(request.data, np.uint8), cv2.IMREAD_COLOR)
    r = model(frame, verbose=False)[0]
    if r.keypoints is None or len(r.keypoints.xy) == 0:
        return jsonify(found=False, feedback="Stand fully in view of the camera")
    kp = r.keypoints.xy[0].cpu().numpy(); conf = r.keypoints.conf[0].cpu().numpy()
    h, w = frame.shape[:2]; ex = s["ex"]
    if ex.get("kind"):      # the six added exercises use exercises_new.analyze()
        res = analyze(s, ex, kp, conf, w, h)
        if not res.get("found"): return jsonify(found=False, feedback=res["feedback"])
        return jsonify(kp=(kp / [w, h]).tolist(), conf=conf.tolist(), **res)
    angles = {}
    for side, (sh, hp, kn, an) in SIDES.items():
        pts = (sh, hp) if ex["metric"] == "hip" else (hp, kn)
        idx = (sh, hp, kn) if ex["metric"] == "hip" else (hp, kn, an)
        if all(conf[i] > 0.4 for i in idx):
            angles[side] = angle(kp[idx[0]], kp[idx[1]], kp[idx[2]])
    if not angles:
        return jsonify(found=False, feedback="Legs not clearly visible")
    cur = min(angles.values()) if ex["side"] == "both" else angles.get(ex["side"])
    if cur is None:
        return jsonify(found=False, feedback=f"{ex['side']} leg not visible")
    # rep state machine: extended -> flexed -> extended
    fb = "Good, keep going"
    s["min"], s["max"] = min(s["min"], cur), max(s["max"], cur)
    if s["stage"] == "up":
        s["cur_min"] = min(s["cur_min"], cur)
        if cur < ex["start_angle"] - 15:
            s["stage"] = "down"
    else:
        s["cur_min"] = min(s["cur_min"], cur)
        if cur > ex["start_angle"] - 10:
            s["reps"] += 1
            if s["cur_min"] <= ex["target_angle"]:
                s["good"] += 1; fb = "Perfect rep!"
            else:
                fb = f"Rep too shallow - reach {int(ex['target_angle'])}° (you reached {int(s['cur_min'])}°)"
            s["stage"], s["cur_min"] = "up", 999
    s["series"].append([round(time.time() - s["t0"], 1), round(cur, 1)])
    return jsonify(found=True, kp=(kp / [w, h]).tolist(), conf=conf.tolist(), angles=angles,
                   current=round(cur, 1), reps=s["reps"], good=s["good"], feedback=fb, stage=s["stage"])

@app.route("/api/finish", methods=["POST"])
@login_required("patient")
def api_finish():
    s = STATE.pop(session["uid"], None)
    if not s: return jsonify(ok=False)
    series = s["series"][::max(1, len(s["series"]) // 150)]
    errs = {str(k)[:80]: int(v) for k, v in list((request.get_json(silent=True) or {}).get("errors", {}).items())[:20]}
    cur = db().execute("INSERT INTO sessions(patient_id,exercise_id,ts,reps,good_reps,min_angle,max_angle,duration,series,errors) VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (session["uid"], s["ex"]["id"], time.strftime("%Y-%m-%d %H:%M"), s["reps"], s["good"],
                  round(s["min"], 1), round(s["max"], 1), round(time.time() - s["t0"], 1), json.dumps(series), json.dumps(errs)))
    sid = cur.lastrowid; db().commit()
    return jsonify(ok=True, session_id=sid, hr=hr_on_finish(DB, session["uid"], sid, s["ex"]["id"], s["ex"]["name"], s["reps"]))

# ---------- height + camera calibration ----------
CALIB = {}   # per-patient live placement result (consecutive OK frames)

@app.route("/api/height", methods=["POST"])
@login_required("patient")
def api_height():
    try: h = float(request.json["height_cm"])
    except (KeyError, TypeError, ValueError): return jsonify(ok=False, error="Enter height in cm"), 400
    if not 100 <= h <= 230: return jsonify(ok=False, error="Height must be between 100 and 230 cm"), 400
    db().execute("UPDATE users SET height_cm=? WHERE id=?", (h, session["uid"])); db().commit()
    return jsonify(ok=True, height=h)

@app.route("/api/guidance")
@login_required("patient")
def api_guidance():
    u = db().execute("SELECT height_cm FROM users WHERE id=?", (session["uid"],)).fetchone()
    if not u["height_cm"]: return jsonify(ok=False), 400
    return jsonify(ok=True, **guidance(u["height_cm"], request.args.get("posture", "standing")))

@app.route("/api/calibrate", methods=["POST"])
@login_required("patient")
def api_calibrate():
    d = db()
    ex = d.execute("SELECT * FROM exercises WHERE id=?", (request.args.get("exercise_id", type=int),)).fetchone()
    u = d.execute("SELECT height_cm FROM users WHERE id=?", (session["uid"],)).fetchone()
    frame = cv2.imdecode(np.frombuffer(request.data, np.uint8), cv2.IMREAD_COLOR)
    h, w = frame.shape[:2]
    r = model(frame, verbose=False)[0]
    c = CALIB.setdefault(session["uid"], dict(streak=0, ts=0, m={}))
    if r.keypoints is None or len(r.keypoints.xy) == 0:
        c["streak"] = 0
        return jsonify(found=False, level="red", ready=False, checks=[], streak=0,
                       message="No person detected. Stand in front of the camera.")
    kp = r.keypoints.xy[0].cpu().numpy(); conf = r.keypoints.conf[0].cpu().numpy()
    res = evaluate(kp, conf, w, h, dict(ex), u["height_cm"] or 170)
    c["streak"] = c["streak"] + 1 if res["ready"] else 0
    c["ts"], c["m"] = time.time(), res["metrics"]
    return jsonify(found=True, kp=(kp / [w, h]).tolist(), conf=conf.tolist(), streak=c["streak"], **res)

if __name__ == "__main__":
    init_db(); app.run(debug=False, port=5000)
