import os, secrets, threading, time
from functools import wraps
from datetime import date
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, Response, abort
from werkzeug.security import check_password_hash, generate_password_hash
import database as db
from camera import camera

BASE=os.path.dirname(os.path.abspath(__file__))
app=Flask(__name__)
def _secret():
    p=os.path.join(BASE,".secret_key")
    if not os.path.exists(p):
        with open(p,"w") as f: f.write(secrets.token_hex(32))
    with open(p) as f: return f.read()
app.secret_key=_secret()
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",PERMANENT_SESSION_LIFETIME=8*3600)
db.init_db()
AVG_MIN_PER_PERSON=1.5

def login_required(admin=False):
    def deco(f):
        @wraps(f)
        def wrapper(*a,**kw):
            if "user" not in session:
                if request.path.startswith("/api") or request.path=="/video_feed": return jsonify(error="login required"),401
                return redirect(url_for("login"))
            if admin and session.get("role")!="admin": abort(403)
            return f(*a,**kw)
        return wrapper
    return deco

@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"]="no-store"
    return resp

@app.route("/")
def index(): return redirect(url_for("dashboard") if "user" in session else url_for("login"))

@app.route("/login",methods=["GET","POST"])
def login():
    if "user" in session: return redirect(url_for("dashboard"))
    error=None
    if request.method=="POST":
        u=request.form.get("username","").strip(); p=request.form.get("password","")
        with db.get_db() as con: row=con.execute("SELECT * FROM users WHERE username=?",(u,)).fetchone()
        if row and check_password_hash(row["password_hash"],p):
            session.clear(); session.permanent=True
            session.update(user=row["username"],name=row["full_name"],role=row["role"])
            return redirect(url_for("dashboard"))
        error="Invalid username or password"
    return render_template("login.html",error=error)

@app.route("/logout")
def logout(): session.clear(); return redirect(url_for("login"))

@app.route("/dashboard")
@login_required()
def dashboard(): return render_template("dashboard.html",page="dashboard")

@app.route("/register", methods=["GET", "POST"])
def register_customer():
    error = None
    result = None
    if request.method == "POST":
        name = (request.form.get("customer_name") or "").strip()
        service = (request.form.get("service") or "").strip()
        if not name or len(name) > 80 or service not in db.SERVICES:
            error = "Please enter a valid name and select a service."
        else:
            code = db.next_token(service, session.get("user"), name)
            result = {"code": code, "name": name, "service": service}
    return render_template("register.html", services=list(db.SERVICES), error=error, result=result)

@app.route("/services")
@login_required()
def services(): return render_template("services.html",page="services",services=list(db.SERVICES))

@app.route("/prediction")
@login_required()
def prediction(): return render_template("services.html",page="prediction",services=list(db.SERVICES))

@app.route("/admin")
@login_required(admin=True)
def admin():
    with db.get_db() as con: tokens=con.execute("SELECT * FROM tokens ORDER BY id DESC LIMIT 50").fetchall()
    return render_template("admin.html",page="admin",tokens=tokens)

@app.route("/reports")
@login_required()
def reports():
    with db.get_db() as con:
        summary=db.report_summary()
        rows=con.execute("SELECT code,service,status,created_at,completed_at FROM tokens ORDER BY id DESC LIMIT 100").fetchall()
        total=con.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]
    return render_template("reports.html",page="reports",summary=summary,rows=rows,total=total)

@app.route("/appointments")
@login_required()
def appointments():
    with db.get_db() as con:
        rows=con.execute("SELECT * FROM appointments WHERE username=? ORDER BY appointment_date,appointment_time",(session["user"],)).fetchall()
    return render_template("appointments.html",page="appointments",appointments=rows,services=list(db.SERVICES))

@app.route("/notifications")
@login_required()
def notifications():
    with db.get_db() as con:
        rows=con.execute("SELECT * FROM notifications WHERE username=? ORDER BY id DESC LIMIT 100",(session["user"],)).fetchall()
    return render_template("notifications.html",page="notifications",notifications=rows)

@app.route("/feedback")
@login_required()
def feedback(): return render_template("feedback.html",page="feedback")

@app.route("/settings",methods=["GET","POST"])
@login_required()
def settings():
    message=None; error=None
    if request.method=="POST":
        name=request.form.get("full_name","").strip()
        old=request.form.get("old_password",""); new=request.form.get("new_password","")
        with db.get_db() as con:
            row=con.execute("SELECT * FROM users WHERE username=?",(session["user"],)).fetchone()
            if not name: error="Name cannot be empty."
            elif old or new:
                if not check_password_hash(row["password_hash"],old): error="Current password is incorrect."
                elif len(new)<8: error="New password must contain at least 8 characters."
                else:
                    con.execute("UPDATE users SET full_name=?,password_hash=? WHERE username=?",(name,generate_password_hash(new),session["user"]))
                    message="Profile and password updated."
            else:
                con.execute("UPDATE users SET full_name=? WHERE username=?",(name,session["user"]))
                message="Profile updated."
        if not error: session["name"]=name
    return render_template("settings.html",page="settings",message=message,error=error)

@app.route("/video_feed")
@login_required()
def video_feed(): return Response(camera.frames(),mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/api/camera",methods=["POST"])
@login_required()
def camera_toggle():
    data=request.get_json(silent=True) or {}; on=bool(data.get("on"))
    try:
        camera.start() if on else camera.stop()
    except Exception as exc:
        return jsonify(on=camera.is_on(), feed=camera.has_feed, error=f"Camera error: {exc}"), 500
    return jsonify(on=camera.is_on(), feed=camera.has_feed, error=camera.error)

@app.route("/api/stats")
@login_required()
def stats():
    counts=db.service_counts()
    summary=db.dashboard_summary()
    faces=camera.count if (camera.is_on() and camera.has_feed) else 0
    return jsonify(people=faces,face_count=faces,wait=round(summary["waiting"]*AVG_MIN_PER_PERSON),
                   serving=db.serving_token(),total_today=summary["total"],waiting=summary["waiting"],
                   completed=summary["completed"],average_wait=summary["average_wait"],
                   services=counts,camera=camera.is_on(),camera_feed=camera.has_feed,
                   camera_error=camera.error,database="Connected")

@app.route("/api/analytics")
@login_required()
def analytics():
    with db.get_db() as con:
        rows=con.execute("""SELECT CAST(strftime('%H',created_at,'localtime') AS INT) h, COUNT(*) c FROM tokens
                            WHERE date(created_at,'localtime')=date('now','localtime') GROUP BY h ORDER BY h""").fetchall()
        statuses=db.report_summary()
    hours={int(r["h"]):r["c"] for r in rows}
    labels=[f"{(h-1)%12+1}{'AM' if h<12 else 'PM'}" for h in range(9,18)]
    summary=db.dashboard_summary()
    return jsonify(labels=labels,values=[hours.get(h,0) for h in range(9,18)],
                   registered=summary["total"],waiting=summary["waiting"],
                   serving=summary["serving_count"],completed=summary["completed"])

@app.route("/api/queue")
@login_required()
def queue_data():
    return jsonify(db.dashboard_summary())

@app.route("/api/token",methods=["POST"])
@login_required()
def get_token():
    data=request.get_json(silent=True) or {}; service=data.get("service","General OPD")
    if service not in db.SERVICES: return jsonify(error="Unknown service"),400
    return jsonify(code=db.next_token(service, session['user']),service=service),201

@app.route("/api/token/<code>")
@login_required()
def token_status(code):
    with db.get_db() as con:
        r=con.execute("SELECT * FROM tokens WHERE code=?",(code.strip().upper(),)).fetchone()
        if not r: return jsonify(error="Token not found. Please check the token number."),404
        ahead=con.execute("""SELECT COUNT(*) FROM tokens WHERE service=? AND status='waiting'
                             AND id < ?""",(r["service"],r["id"])).fetchone()[0]
    wait=0 if r["status"] in ("serving","done") else round((ahead+1)*AVG_MIN_PER_PERSON)
    return jsonify(code=r["code"],service=r["service"],status=r["status"],ahead=ahead,wait=wait)

@app.route("/api/next",methods=["POST"])
@login_required(admin=True)
def next_in_line():
    data=request.get_json(silent=True) or {}; code=db.call_next(data.get("service"))
    return jsonify(ok=True,code=code)

@app.route("/api/token/<code>/complete",methods=["POST"])
@login_required(admin=True)
def complete(code):
    if not db.complete_token(code): return jsonify(error="Token not found or already completed"),404
    return jsonify(ok=True)

@app.route("/api/appointments",methods=["POST"])
@login_required()
def book_appointment():
    data=request.get_json(silent=True) or {}
    name=(data.get("patient_name") or "").strip(); service=data.get("service")
    day=data.get("date",""); tm=data.get("time",""); notes=(data.get("notes") or "").strip()
    if not name or service not in db.SERVICES or not day or not tm: return jsonify(error="Please complete all required fields."),400
    try:
        if date.fromisoformat(day)<date.today(): return jsonify(error="Choose today or a future date."),400
    except ValueError: return jsonify(error="Invalid appointment date."),400
    with db.get_db() as con:
        cur=con.execute("INSERT INTO appointments(username,patient_name,service,appointment_date,appointment_time,notes) VALUES(?,?,?,?,?,?)",
                        (session["user"],name,service,day,tm,notes))
        con.execute("INSERT INTO notifications(username,title,message) VALUES(?,?,?)",
                    (session["user"],"Appointment booked",f"{service} appointment booked for {day} at {tm}."))
        aid=cur.lastrowid
    return jsonify(ok=True,id=aid,message="Appointment booked successfully."),201

@app.route("/api/appointments/<int:aid>/cancel",methods=["POST"])
@login_required()
def cancel_appointment(aid):
    with db.get_db() as con:
        cur=con.execute("UPDATE appointments SET status='Cancelled' WHERE id=? AND username=? AND status='Booked'",(aid,session["user"]))
    if not cur.rowcount: return jsonify(error="Appointment cannot be cancelled."),404
    return jsonify(ok=True)

@app.route("/api/feedback",methods=["POST"])
@login_required()
def submit_feedback():
    data=request.get_json(silent=True) or {}
    try: rating=int(data.get("rating",0))
    except (ValueError,TypeError): rating=0
    message=(data.get("message") or "").strip()
    if rating not in range(1,6) or not message: return jsonify(error="Select a rating and enter feedback."),400
    with db.get_db() as con:
        con.execute("INSERT INTO feedback(username,rating,message) VALUES(?,?,?)",(session["user"],rating,message))
        if session.get("role")=="admin":
            pass
        else:
            con.execute("INSERT INTO notifications(username,title,message) VALUES(?,?,?)",(session["user"],"Feedback received","Thank you for your feedback."))
    return jsonify(ok=True,message="Thank you. Your feedback has been saved.")

@app.route("/api/notifications")
@login_required()
def notification_count():
    with db.get_db() as con:
        count=con.execute("SELECT COUNT(*) FROM notifications WHERE username=? AND is_read=0",(session["user"],)).fetchone()[0]
    return jsonify(unread=count)

@app.route("/api/notifications/read",methods=["POST"])
@login_required()
def mark_notifications_read():
    with db.get_db() as con: con.execute("UPDATE notifications SET is_read=1 WHERE username=?",(session["user"],))
    return jsonify(ok=True)

def _logger():
    while True:
        time.sleep(60)
        if camera.is_on() and camera.has_feed: db.log_people(camera.count)
threading.Thread(target=_logger,daemon=True).start()

if __name__=="__main__":
    # Camera starts only when user presses Camera On; prevents unwanted webcam lock.
    # 0.0.0.0 allows other devices on the same Wi-Fi to open the site.
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False, threaded=True)
