"""SupportPilot - business website with an AI customer-support chatbot and admin panel.

Run:  pip install -r requirements.txt
      flask --app app init-db --demo
      flask --app app run
Optional AI mode: set LLM_API_KEY (any OpenAI-compatible API), see README.
"""
import csv
import io
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

import click
from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import llm
from knowledge import FAQIndex

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MATCH_THRESHOLD = 0.22
GREETING = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|namaste|vanakkam)\b", re.I)
THANKS = re.compile(r"\b(thanks|thank you|thx|great|perfect|ok(ay)?)\b[\s!.]*$", re.I)

DEFAULT_FAQS = [
    ("Pricing", "How much does home cleaning cost?",
     "Standard home cleaning starts at $60 for a 1-bedroom home and $25 for each extra bedroom. Deep cleaning starts at $120. You get a fixed quote before we start.",
     "price cost rate charge quote cleaning deep clean"),
    ("Pricing", "What is your plumbing call-out fee?",
     "Our plumbing visit fee is $40, which covers the first 30 minutes of work. Parts are charged separately and always approved by you first.",
     "plumber plumbing fee leak leaking pipe tap kitchen bathroom drain toilet blocked call out visit charge"),
    ("Pricing", "How much is an AC service?",
     "A standard split AC service (filter clean, coil wash and gas pressure check) is $35 per unit. Gas top-up is quoted after inspection.",
     "ac air conditioner aircon service gas cooling price"),
    ("Booking", "How do I book a service?",
     "You can book online from the Book a service button, or tell me what you need here and leave your phone number. We confirm every booking by SMS within 30 minutes.",
     "book booking appointment schedule reserve slot"),
    ("Booking", "Can I reschedule or cancel my booking?",
     "Yes. Reschedule or cancel for free up to 4 hours before your slot. Later cancellations have a $10 fee.",
     "reschedule cancel change date time refund"),
    ("Coverage", "Which areas do you serve?",
     "We currently cover the whole city and suburbs within 25 km of the centre. Share your area or postcode and I'll confirm.",
     "area location city suburb postcode serve cover near"),
    ("Hours", "What are your working hours?",
     "Our team works Monday to Saturday, 8 am to 8 pm. Emergency plumbing and electrical help is available 24/7 for an extra $20.",
     "hours open time timing sunday emergency night"),
    ("Payments", "What payment methods do you accept?",
     "We accept cards, UPI, bank transfer and cash. You pay only after the job is done and you're happy with it.",
     "pay payment card cash upi transfer invoice"),
    ("Quality", "Are your technicians verified?",
     "Yes. Every technician is background-checked, trained in-house and insured, so any accidental damage during the job is covered.",
     "verified safe trusted background check insured insurance staff technician"),
    ("Quality", "Do you give a warranty on repairs?",
     "All repairs come with a 30-day service warranty. If the same problem comes back, we fix it again for free.",
     "warranty guarantee repair again problem return"),
    ("Services", "Do you do electrical work?",
     "Yes: wiring repairs, switch and socket fitting, fan and light installation, and fault finding. The visit fee is $40, including the first 30 minutes.",
     "electric electrical electrician wiring switch fan light socket"),
    ("Services", "Do I need to provide cleaning supplies?",
     "No. Our cleaners bring all equipment and eco-friendly products. If you prefer your own products, just let us know.",
     "supplies products equipment eco chemicals bring vacuum"),
]


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_hex(16)),
        DATABASE=os.environ.get("DATABASE", os.path.join(BASE_DIR, "supportpilot.db")),
        BUSINESS_NAME=os.environ.get("BUSINESS_NAME", "GreenLeaf Home Services"),
        ADMIN_PASSWORD_HASH=generate_password_hash(os.environ.get("ADMIN_PASSWORD", "admin123")),
    )
    if test_config:
        app.config.update(test_config)

    # ---------- database ----------
    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def now():
        return datetime.now().isoformat(timespec="seconds")

    def init_db(demo=False):
        db = get_db()
        with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
            db.executescript(f.read())
        if db.execute("SELECT COUNT(*) FROM faqs").fetchone()[0] == 0:
            db.executemany("INSERT INTO faqs (category, question, answer, keywords, created_at) VALUES (?, ?, ?, ?, ?)",
                           [(*f, now()) for f in DEFAULT_FAQS])
        db.commit()
        if demo and db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0:
            for i, q in enumerate(["How much does deep cleaning cost?", "do you work on sundays",
                                   "Can you fix a leaking kitchen tap?", "Do you clean swimming pools?",
                                   "Is AC gas refill included?", "Can I pay with UPI?",
                                   "Do you install solar panels?", "are your staff insured"]):
                handle_message(f"demo-{i}", q)
            db.executemany("INSERT INTO leads (session_id, name, contact, message, status, created_at) VALUES (?, ?, ?, ?, ?, ?)", [
                ("demo-3", "Rahul Menon", "+91 98450 11223", "Need a quote for pool cleaning every month", "new", now()),
                ("demo-6", "Sarah Lee", "sarah.lee@example.com", "Interested in rooftop solar installation", "contacted", now()),
            ])
            db.commit()

    @app.cli.command("init-db")
    @click.option("--demo", is_flag=True, help="Also add sample conversations and leads.")
    def init_db_command(demo):
        init_db(demo=demo)
        click.echo("Database ready.")

    app.init_db = init_db

    # ---------- chatbot core ----------
    def load_index():
        return FAQIndex(get_db().execute("SELECT * FROM faqs").fetchall())

    def log(session_id, role, text, source="", faq_id=None, score=None):
        get_db().execute(
            "INSERT INTO messages (session_id, role, text, source, faq_id, score, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, role, text, source, faq_id, score, now()))

    def popular_questions(limit=3):
        return [r["question"] for r in get_db().execute(
            "SELECT question FROM faqs ORDER BY id LIMIT ?", (limit,)).fetchall()]

    def handle_message(session_id, text):
        """Decide the reply for one customer message and log both sides. Returns the JSON payload."""
        db = get_db()
        history = [(r["role"], r["text"]) for r in db.execute(
            "SELECT role, text FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 6", (session_id,))][::-1]
        log(session_id, "user", text)
        hits = load_index().search(text, k=3)
        best_score, best = hits[0] if hits else (0.0, None)
        suggestions = [f["question"] for s, f in hits[1:3] if s >= 0.12] or popular_questions()
        lead_form = False

        if GREETING.match(text) and best_score < MATCH_THRESHOLD:
            reply, source = (f"Hi! I'm the {app.config['BUSINESS_NAME']} assistant. Ask me about prices, "
                             "booking, service areas or anything else."), "smalltalk"
            suggestions = popular_questions()
        elif THANKS.search(text) and best_score < MATCH_THRESHOLD:
            reply, source = "You're welcome! Anything else I can help with?", "smalltalk"
        else:
            reply, source = None, ""
            if llm.enabled():
                context = [f for s, f in hits if s >= 0.1]
                reply = llm.chat(app.config["BUSINESS_NAME"], context, history, text)
                source = "ai" if reply else ""
            if reply is None and best_score >= MATCH_THRESHOLD:
                reply, source = best["answer"], "faq"
            if reply is None:
                reply, source = ("I'm not sure about that one yet. Leave your name and phone or email "
                                 "and our team will reply within 1 business hour."), "fallback"
                lead_form = True
        log(session_id, "bot", reply, source, best["id"] if best and source == "faq" else None, best_score)
        db.commit()
        return {"reply": reply, "source": source, "suggestions": suggestions, "lead_form": lead_form}

    # ---------- security helpers ----------
    @app.context_processor
    def inject_globals():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"business": app.config["BUSINESS_NAME"], "csrf_token": session["csrf"], "ai_mode": llm.enabled()}

    @app.before_request
    def csrf_protect():
        if request.method != "POST":
            return
        token = request.headers.get("X-CSRF-Token") if request.is_json else request.form.get("csrf")
        if token != session.get("csrf"):
            abort(400, "Invalid form token, please reload the page.")

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("admin"):
                return redirect(url_for("admin_login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    # ---------- public ----------
    @app.route("/")
    def index():
        return render_template("index.html", popular=popular_questions(3))

    @app.route("/api/chat", methods=["POST"])
    def api_chat():
        data = request.get_json(silent=True) or {}
        text = str(data.get("message", "")).strip()[:500]
        session_id = re.sub(r"[^a-zA-Z0-9-]", "", str(data.get("session_id", "")))[:40]
        if not text or not session_id:
            return jsonify(error="Message and session_id are required."), 400
        return jsonify(handle_message(session_id, text))

    @app.route("/api/lead", methods=["POST"])
    def api_lead():
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()[:80]
        contact = str(data.get("contact", "")).strip()[:120]
        if not name or not re.search(r"(@|\d{6,})", contact.replace(" ", "")):
            return jsonify(error="Please enter your name and a valid phone number or email."), 400
        db = get_db()
        db.execute("INSERT INTO leads (session_id, name, contact, message, created_at) VALUES (?, ?, ?, ?, ?)",
                   (str(data.get("session_id", ""))[:40], name, contact, str(data.get("message", ""))[:500], now()))
        db.commit()
        return jsonify(ok=True, reply=f"Thanks {name.split()[0]}! Our team will contact you shortly.")

    # ---------- admin ----------
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            if check_password_hash(app.config["ADMIN_PASSWORD_HASH"], request.form.get("password", "")):
                session["admin"] = True
                nxt = request.args.get("next", "")
                return redirect(nxt if nxt.startswith("/admin") else url_for("admin_dashboard"))
            flash("Wrong password.", "error")
        return render_template("admin_login.html")

    @app.route("/admin/logout", methods=["POST"])
    def admin_logout():
        session.pop("admin", None)
        return redirect(url_for("index"))

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        db = get_db()
        since = (date.today() - timedelta(days=6)).isoformat()
        bot = db.execute("SELECT source, COUNT(*) c FROM messages WHERE role = 'bot' AND created_at >= ? GROUP BY source",
                         (since,)).fetchall()
        counts = {r["source"]: r["c"] for r in bot}
        questions = sum(counts.values())
        answered = counts.get("faq", 0) + counts.get("ai", 0) + counts.get("smalltalk", 0)
        stats = {
            "conversations": db.execute("SELECT COUNT(DISTINCT session_id) FROM messages WHERE created_at >= ?",
                                        (since,)).fetchone()[0],
            "questions": questions,
            "answer_rate": round(100 * answered / questions) if questions else 0,
            "new_leads": db.execute("SELECT COUNT(*) FROM leads WHERE status = 'new'").fetchone()[0],
        }
        unanswered = db.execute(
            "SELECT u.text, u.created_at FROM messages b JOIN messages u ON u.id = b.id - 1"
            " WHERE b.role = 'bot' AND b.source = 'fallback' ORDER BY b.id DESC LIMIT 8").fetchall()
        recent = db.execute(
            "SELECT m.*, f.question AS faq_question FROM messages m LEFT JOIN faqs f ON f.id = m.faq_id"
            " ORDER BY m.id DESC LIMIT 12").fetchall()
        leads = db.execute("SELECT * FROM leads ORDER BY id DESC LIMIT 5").fetchall()
        return render_template("admin_dashboard.html", stats=stats, unanswered=unanswered,
                               recent=recent[::-1], leads=leads)

    @app.route("/admin/faqs", methods=["GET", "POST"])
    @admin_required
    def admin_faqs():
        db = get_db()
        if request.method == "POST":
            q, a = request.form.get("question", "").strip(), request.form.get("answer", "").strip()
            if not q or not a:
                flash("Question and answer are both required.", "error")
            else:
                faq_id = request.form.get("id", type=int)
                fields = (request.form.get("category", "General").strip() or "General", q, a,
                          request.form.get("keywords", "").strip())
                if faq_id:
                    db.execute("UPDATE faqs SET category = ?, question = ?, answer = ?, keywords = ? WHERE id = ?",
                               (*fields, faq_id))
                    flash("FAQ updated. The chatbot uses it right away.", "ok")
                else:
                    db.execute("INSERT INTO faqs (category, question, answer, keywords, created_at) VALUES (?, ?, ?, ?, ?)",
                               (*fields, now()))
                    flash("FAQ added. The chatbot uses it right away.", "ok")
                db.commit()
            return redirect(url_for("admin_faqs"))
        edit = None
        if request.args.get("edit", type=int):
            edit = db.execute("SELECT * FROM faqs WHERE id = ?", (request.args.get("edit", type=int),)).fetchone()
        faqs = db.execute("SELECT * FROM faqs ORDER BY category, id").fetchall()
        return render_template("admin_faqs.html", faqs=faqs, edit=edit, prefill=request.args.get("q", ""))

    @app.route("/admin/faqs/<int:faq_id>/delete", methods=["POST"])
    @admin_required
    def admin_delete_faq(faq_id):
        db = get_db()
        db.execute("DELETE FROM faqs WHERE id = ?", (faq_id,))
        db.commit()
        flash("FAQ deleted.", "ok")
        return redirect(url_for("admin_faqs"))

    @app.route("/admin/leads")
    @admin_required
    def admin_leads():
        leads = get_db().execute("SELECT * FROM leads ORDER BY id DESC").fetchall()
        return render_template("admin_leads.html", leads=leads)

    @app.route("/admin/leads/<int:lead_id>/status", methods=["POST"])
    @admin_required
    def admin_lead_status(lead_id):
        status = request.form.get("status")
        if status not in ("new", "contacted", "closed"):
            abort(400)
        db = get_db()
        db.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))
        db.commit()
        return redirect(url_for("admin_leads"))

    @app.route("/admin/leads.csv")
    @admin_required
    def admin_leads_csv():
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Name", "Contact", "Message", "Status", "Created"])
        for r in get_db().execute("SELECT * FROM leads ORDER BY id DESC"):
            writer.writerow([r["name"], r["contact"], r["message"], r["status"], r["created_at"]])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=leads.csv"})

    return app


app = create_app()

if __name__ == "__main__":
    with app.app_context():
        app.init_db(demo=True)
    app.run(debug=True)
