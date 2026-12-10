
import io
import json
import secrets
import hashlib

from datetime import datetime, timedelta
from functools import wraps

import mysql.connector

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify, make_response
)

from werkzeug.security import check_password_hash
from openpyxl import Workbook

from config import Config


app = Flask(__name__)
app.config.from_object(Config)

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax"
)


# ---------------- DATABASE ----------------

def db():
    return mysql.connector.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME
    )


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------- ADMIN SECURITY ----------------

def admin_required(func):

    @wraps(func)
    def wrapper(*args, **kwargs):

        if not session.get("admin_id"):
            return redirect(url_for("login"))

        return func(*args, **kwargs)

    return wrapper


@app.route("/")
def index():
    return redirect(
        url_for("dashboard")
        if session.get("admin_id")
        else url_for("login")
    )


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == 'GET':
        session.pop('_flashes', None)

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        conn = db()
        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM admins WHERE username=%s",
            (username,)
        )

        admin = cursor.fetchone()

        cursor.close()
        conn.close()

        if admin and check_password_hash(
            admin["password_hash"], password
        ):

            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]

            return redirect(url_for("dashboard"))

        flash("Invalid username or password.", "error")

    if request.method == "GET":
        session.pop("_flashes", None)

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():

    session.clear()
    return redirect(url_for("login"))


# ---------------- DASHBOARD ----------------

@app.route("/dashboard")
@admin_required
def dashboard():

    conn = db()
    cursor = conn.cursor(dictionary=True)

    stats = {}

    for name, table in [
        ("teachers", "teachers"),
        ("students", "students"),
        ("exams", "exams"),
        ("assignments", "assignments")
    ]:

        cursor.execute(
            f"SELECT COUNT(*) AS total FROM {table}"
        )

        stats[name] = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT s.full_name, s.roll_no, s.class_name,
               e.title, a.status,
               r.obtained_marks, r.total_marks, r.percentage

        FROM assignments a
        JOIN students s ON s.id=a.student_id
        JOIN exams e ON e.id=a.exam_id
        LEFT JOIN results r ON r.assignment_id=a.id

        ORDER BY a.id DESC LIMIT 15
    """)

    recent = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "dashboard.html",
        stats=stats,
        recent=recent
    )


# ---------------- TEACHERS ----------------

@app.route("/teachers", methods=["GET", "POST"])
@admin_required
def teachers():

    conn = db()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":

        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()

        if name:

            cursor.execute("""
                INSERT INTO teachers(full_name, email, subject)
                VALUES (%s, %s, %s)
            """, (name, email, subject))

            conn.commit()

            flash("Teacher added successfully.", "success")

        else:
            flash("Teacher name is required.", "error")

    cursor.execute(
        "SELECT * FROM teachers ORDER BY id DESC"
    )

    teacher_list = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "teachers.html",
        teachers=teacher_list
    )

# ---------------- STUDENTS ----------------

@app.route("/students", methods=["GET", "POST"])
@admin_required
def students():

    conn = db()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":

        name = request.form.get("full_name", "").strip()
        roll = request.form.get("roll_no", "").strip()
        class_name = request.form.get("class_name", "").strip()
        division = request.form.get("division", "").strip()

        if not name or not roll:
            flash("Student name and roll number are required.", "error")
        else:
            try:
                cursor.execute("""
                    INSERT INTO students
                    (full_name, roll_no, class_name, division)
                    VALUES (%s, %s, %s, %s)
                """, (name, roll, class_name, division))

                conn.commit()
                flash("Student added successfully.", "success")

            except mysql.connector.IntegrityError:
                conn.rollback()
                flash("A student with this roll number and class already exists.", "error")

    cursor.execute("""
        SELECT * FROM students
        ORDER BY id DESC
    """)

    student_list = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "students.html",
        students=student_list
    )


# ---------------- CREATE EXAM ----------------

@app.route("/exams/new", methods=["GET", "POST"])
@admin_required
def create_exam():

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        subject = request.form.get("subject", "").strip()

        try:
            duration = int(request.form.get("duration", 30))
        except ValueError:
            duration = 0

        questions = request.form.getlist("question_text[]")
        types = request.form.getlist("question_type[]")
        marks_list = request.form.getlist("marks[]")

        if not title or not 1 <= duration <= 240:
            flash("Enter a valid examination title and duration.", "error")
            return redirect(url_for("create_exam"))

        if not questions:
            flash("Add at least one question.", "error")
            return redirect(url_for("create_exam"))

        conn = db()
        cursor = conn.cursor()

        try:

            cursor.execute("""
                INSERT INTO exams(title, subject, duration_minutes)
                VALUES (%s, %s, %s)
            """, (title, subject, duration))

            exam_id = cursor.lastrowid

            for i, question_text in enumerate(questions):

                question_text = question_text.strip()

                if not question_text:
                    raise ValueError("Question text cannot be empty.")

                qtype = types[i]

                if qtype not in ("single", "multiple"):
                    raise ValueError("Invalid question type.")

                try:
                    marks = float(marks_list[i])
                except (ValueError, IndexError):
                    raise ValueError("Invalid question marks.")

                if marks <= 0:
                    raise ValueError("Marks must be positive.")

                options = request.form.getlist(f"options_{i}[]")
                correct = request.form.getlist(f"correct_{i}[]")

                if len(options) < 2 or any(not x.strip() for x in options):
                    raise ValueError("Each question needs at least two options.")

                correct_indices = set(correct)

                if not correct_indices:
                    raise ValueError("Select at least one correct answer.")

                if any(
                    not x.isdigit() or int(x) >= len(options)
                    for x in correct_indices
                ):
                    raise ValueError("Invalid correct answer selection.")

                if qtype == "single" and len(correct_indices) != 1:
                    raise ValueError(
                        "Single-choice questions need exactly one correct answer."
                    )

                cursor.execute("""
                    INSERT INTO questions
                    (exam_id, question_text, question_type, marks, question_order)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    exam_id, question_text, qtype, marks, i + 1
                ))

                qid = cursor.lastrowid

                for j, option in enumerate(options):

                    cursor.execute("""
                        INSERT INTO options
                        (question_id, option_text, is_correct, option_order)
                        VALUES (%s, %s, %s, %s)
                    """, (
                        qid,
                        option.strip(),
                        int(str(j) in correct_indices),
                        j + 1
                    ))

            conn.commit()
            flash("Examination created successfully.", "success")

        except Exception as error:

            conn.rollback()
            flash(str(error), "error")

        finally:

            cursor.close()
            conn.close()

        return redirect(url_for("assignments"))

    return render_template("create_exam.html")


# ---------------- EXAMS LIST ----------------

@app.route("/exams")
@admin_required
def exams():

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            e.id,
            e.title,
            e.subject,
            e.duration_minutes,
            e.created_at,
            COUNT(DISTINCT q.id) AS total_questions,
            COUNT(DISTINCT a.id) AS total_assignments

        FROM exams e

        LEFT JOIN questions q
            ON q.exam_id = e.id

        LEFT JOIN assignments a
            ON a.exam_id = e.id

        GROUP BY
            e.id,
            e.title,
            e.subject,
            e.duration_minutes,
            e.created_at

        ORDER BY e.id DESC
    """)

    exam_list = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "exams.html",
        exams=exam_list
    )

# ---------------- ASSIGN EXAM ----------------


@app.route("/assignments", methods=["GET", "POST"])
@admin_required
def assignments():

    conn = db()
    cursor = conn.cursor(dictionary=True)

    generated_link = None
    access_code = None

    if request.method == "POST":
        try:
            exam_id = int(request.form["exam_id"])
            teacher_id = int(request.form["teacher_id"])
            duration = int(request.form["duration"])

            if not 1 <= duration <= 240:
                raise ValueError("Duration must be between 1 and 240 minutes.")

            cursor.execute(
                "SELECT id FROM exams WHERE id=%s",
                (exam_id,)
            )
            if not cursor.fetchone():
                raise ValueError("Examination not found.")

            cursor.execute(
                "SELECT id FROM teachers WHERE id=%s AND is_active=1",
                (teacher_id,)
            )
            if not cursor.fetchone():
                raise ValueError("Please select an active teacher.")

            share_token = secrets.token_urlsafe(32)
            access_code = secrets.token_hex(4).upper()

            cursor.execute("""
                INSERT INTO exam_links
                (exam_id, teacher_id, share_token_hash,
                 test_code_hash, duration_minutes)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                exam_id,
                teacher_id,
                token_hash(share_token),
                token_hash(access_code),
                duration
            ))

            conn.commit()

            generated_link = (
                request.url_root.rstrip("/")
                + url_for("student_join", share_token=share_token)
            )

        except Exception as error:
            conn.rollback()
            flash(str(error), "error")

    cursor.execute("SELECT * FROM exams ORDER BY id DESC")
    exams = cursor.fetchall()

    cursor.execute("""
        SELECT * FROM teachers
        WHERE is_active=1 ORDER BY full_name
    """)
    teacher_list = cursor.fetchall()

    cursor.execute("""
        SELECT s.full_name, s.roll_no, s.class_name, s.division,
               e.title, a.status, a.duration_minutes
        FROM assignments a
        JOIN students s ON s.id=a.student_id
        JOIN exams e ON e.id=a.exam_id
        ORDER BY a.id DESC
    """)
    assigned = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "assignments.html",
        exams=exams,
        teachers=teacher_list,
        assignments=assigned,
        generated_link=generated_link,
        access_code=access_code
    )

@app.route("/join/<share_token>", methods=["GET", "POST"])
def student_join(share_token):

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT el.*, e.title, e.subject, t.full_name AS teacher_name
        FROM exam_links el
        JOIN exams e ON e.id=el.exam_id
        JOIN teachers t ON t.id=el.teacher_id
        WHERE el.share_token_hash=%s AND el.is_active=1
    """, (token_hash(share_token),))

    exam_link = cursor.fetchone()

    if not exam_link:
        cursor.close()
        conn.close()
        return render_template("link_closed.html"), 410

    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        roll = request.form.get("roll_no", "").strip()
        class_name = request.form.get("class_name", "").strip()
        division = request.form.get("division", "").strip()
        teacher_id = request.form.get("teacher_id", "").strip()
        entered_code = request.form.get("test_code", "").strip().upper()

        if (
            not name or not roll or not class_name or not division
            or teacher_id != str(exam_link["teacher_id"])
            or not secrets.compare_digest(
                token_hash(entered_code),
                exam_link["test_code_hash"]
            )
        ):
            flash("Please check your details and examination access code.", "error")
        else:
            try:
                cursor.execute("""
                    SELECT id FROM students
                    WHERE roll_no=%s AND class_name=%s AND division=%s
                """, (roll, class_name, division))

                student = cursor.fetchone()

                if student:
                    student_id = student["id"]
                    cursor.execute("""
                        UPDATE students SET full_name=%s WHERE id=%s
                    """, (name, student_id))
                else:
                    cursor.execute("""
                        INSERT INTO students
                        (full_name, roll_no, class_name, division)
                        VALUES (%s, %s, %s, %s)
                    """, (name, roll, class_name, division))
                    student_id = cursor.lastrowid

                # Prevent the same student from starting this shared test twice.
                cursor.execute("""
                    SELECT id FROM assignments
                    WHERE exam_id=%s AND student_id=%s
                """, (exam_link["exam_id"], student_id))

                if cursor.fetchone():
                    conn.rollback()
                    flash("You have already started or submitted this examination.", "error")
                else:
                    individual_token = secrets.token_urlsafe(32)

                    cursor.execute("""
                        INSERT INTO assignments
                        (exam_id, student_id, teacher_id, token_hash,
                         duration_minutes)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        exam_link["exam_id"],
                        student_id,
                        exam_link["teacher_id"],
                        token_hash(individual_token),
                        exam_link["duration_minutes"]
                    ))

                    conn.commit()

                    cursor.close()
                    conn.close()

                    return redirect(
                        url_for("student_exam", token=individual_token)
                    )

            except mysql.connector.IntegrityError:
                conn.rollback()
                flash("These student details are already registered for this test.", "error")

    cursor.close()
    conn.close()

    return render_template(
        "student_join.html",
        exam_link=exam_link
    )



# ---------------- STUDENT ASSIGNMENT ----------------

def get_assignment(token):

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT a.*, s.full_name, s.roll_no,
               s.class_name, s.division,
               e.title, e.subject

        FROM assignments a
        JOIN students s ON s.id=a.student_id
        JOIN exams e ON e.id=a.exam_id

        WHERE a.token_hash=%s
    """, (token_hash(token),))

    assignment = cursor.fetchone()

    cursor.close()
    conn.close()

    return assignment


# ---------------- START OR RESUME EXAM ----------------

def get_or_start_attempt(assignment):

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM exam_attempts
        WHERE assignment_id=%s
    """, (assignment["id"],))

    attempt = cursor.fetchone()

    now = datetime.utcnow()

    if not attempt and assignment["status"] == "assigned":

        deadline = now + timedelta(
            minutes=assignment["duration_minutes"]
        )

        cursor.execute("""
            INSERT INTO exam_attempts
            (assignment_id, started_at, deadline_at)
            VALUES (%s, %s, %s)
        """, (assignment["id"], now, deadline))

        cursor.execute("""
            UPDATE assignments SET status='in_progress'
            WHERE id=%s AND status='assigned'
        """, (assignment["id"],))

        conn.commit()

        cursor.execute("""
            SELECT * FROM exam_attempts
            WHERE assignment_id=%s
        """, (assignment["id"],))

        attempt = cursor.fetchone()

    cursor.close()
    conn.close()

    return attempt


# ---------------- SAVE ANSWERS ----------------

def save_answers(assignment, attempt, form):

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id FROM questions WHERE exam_id=%s
    """, (assignment["exam_id"],))

    question_ids = [row["id"] for row in cursor.fetchall()]

    for qid in question_ids:

        selected = form.getlist(f"q_{qid}")

        cursor.execute("""
            INSERT INTO student_answers
            (attempt_id, question_id, selected_option_ids)
            VALUES (%s, %s, %s)

            ON DUPLICATE KEY UPDATE
            selected_option_ids=VALUES(selected_option_ids)
        """, (
            attempt["id"],
            qid,
            json.dumps([int(x) for x in selected])
        ))

    conn.commit()
    cursor.close()
    conn.close()


# ---------------- AUTOMATIC EVALUATION ----------------

def finalize_exam(assignment, attempt):

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT q.id, q.marks, q.question_type,

        GROUP_CONCAT(
            CASE WHEN o.is_correct=1 THEN o.id END
        ) AS correct_ids

        FROM questions q
        LEFT JOIN options o ON o.question_id=q.id

        WHERE q.exam_id=%s
        GROUP BY q.id
    """, (assignment["exam_id"],))

    questions = cursor.fetchall()

    cursor.execute("""
        SELECT question_id, selected_option_ids
        FROM student_answers WHERE attempt_id=%s
    """, (attempt["id"],))

    answers = {
        row["question_id"]: json.loads(row["selected_option_ids"])
        for row in cursor.fetchall()
    }

    total = 0
    score = 0
    correct = 0
    incorrect = 0
    unanswered = 0

    for q in questions:

        marks = float(q["marks"])
        total += marks

        right = sorted(
            int(x) for x in (q["correct_ids"] or "").split(",") if x
        )

        selected = sorted(answers.get(q["id"], []))

        if not selected:
            unanswered += 1

        elif selected == right:
            score += marks
            correct += 1

        else:
            incorrect += 1

    now = datetime.utcnow()

    elapsed = max(
        0,
        int((now - attempt["started_at"]).total_seconds())
    )

    percentage = score / total * 100 if total else 0

    cursor.execute("""
        UPDATE exam_attempts
        SET status='submitted', submitted_at=%s
        WHERE id=%s AND status='in_progress'
    """, (now, attempt["id"]))

    if cursor.rowcount:

        cursor.execute("""
            UPDATE assignments SET status='completed'
            WHERE id=%s
        """, (assignment["id"],))

        cursor.execute("""
            INSERT INTO results
            (
                assignment_id, attempt_id,
                total_marks, obtained_marks, percentage,
                correct_count, incorrect_count,
                unanswered_count, time_taken_seconds
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (
            assignment["id"], attempt["id"],
            total, score, percentage,
            correct, incorrect, unanswered, elapsed
        ))

    conn.commit()
    cursor.close()
    conn.close()


# ---------------- STUDENT EXAM ----------------


@app.route("/exam/<token>", methods=["GET", "POST"])
def student_exam(token):
    assignment = get_assignment(token)

    if not assignment:
        return render_template("link_closed.html"), 410

    # A submitted exam must never show the questions again.
    if assignment["status"] == "completed":
        return render_template(
            "submission_success.html",
            assignment=assignment
        ), 200

    if assignment["status"] in ("expired", "revoked"):
        return render_template("link_closed.html"), 410

    attempt = get_or_start_attempt(assignment)

    if not attempt or attempt["status"] != "in_progress":
        return render_template("link_closed.html"), 410

    now = datetime.utcnow()

    # Handle manual or automatic form submission first.
    if request.method == "POST":
        # Allow a tiny network delay at the timer boundary.
        if now <= attempt["deadline_at"] + timedelta(seconds=2):
            save_answers(assignment, attempt, request.form)

        finalize_exam(assignment, attempt)

        return redirect(url_for("student_exam", token=token), code=303)

    # If the deadline passed without a submission, finalize saved answers.
    if now >= attempt["deadline_at"]:
        finalize_exam(assignment, attempt)

        return render_template(
            "submission_success.html",
            assignment=assignment
        ), 200

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM questions
        WHERE exam_id=%s ORDER BY question_order
    """, (assignment["exam_id"],))

    questions = cursor.fetchall()

    for question in questions:
        cursor.execute("""
            SELECT id, option_text FROM options
            WHERE question_id=%s ORDER BY option_order
        """, (question["id"],))

        question["options"] = cursor.fetchall()

    cursor.close()
    conn.close()

    remaining = max(
        0,
        int((attempt["deadline_at"] - datetime.utcnow()).total_seconds())
    )

    response = make_response(render_template(
        "student_exam.html",
        assignment=assignment,
        questions=questions,
        remaining=remaining,
        token=token
    ))

    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"

    return response


# ---------------- AUTOSAVE ----------------

@app.post("/exam/<token>/save")
def autosave(token):

    assignment = get_assignment(token)

    if not assignment or assignment["status"] != "in_progress":
        return jsonify(error="Exam unavailable"), 410

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM exam_attempts
        WHERE assignment_id=%s
    """, (assignment["id"],))

    attempt = cursor.fetchone()

    if not attempt or attempt["status"] != "in_progress":

        cursor.close()
        conn.close()

        return jsonify(error="Exam unavailable"), 410

    if datetime.utcnow() >= attempt["deadline_at"]:

        cursor.close()
        conn.close()

        finalize_exam(assignment, attempt)

        return jsonify(error="Time expired"), 410

    data = request.get_json(silent=True) or {}

    try:
        qid = int(data.get("question_id", 0))
        selected = data.get("selected_option_ids", [])

        if not isinstance(selected, list) or len(selected) > 20:
            raise ValueError()

        selected = [int(x) for x in selected]

        if len(set(selected)) != len(selected):
            raise ValueError()

    except (ValueError, TypeError):
        cursor.close()
        conn.close()
        return jsonify(error="Invalid answer"), 400

    cursor.execute("""
        SELECT question_type FROM questions
        WHERE id=%s AND exam_id=%s
    """, (qid, assignment["exam_id"]))

    question = cursor.fetchone()

    if not question:
        cursor.close()
        conn.close()
        return jsonify(error="Invalid question"), 400

    if question["question_type"] == "single" and len(selected) > 1:
        cursor.close()
        conn.close()
        return jsonify(error="Only one option is allowed"), 400

    if selected:

        placeholders = ",".join(["%s"] * len(selected))

        cursor.execute(
            f"""
            SELECT id FROM options
            WHERE question_id=%s AND id IN ({placeholders})
            """,
            [qid] + selected
        )

        valid_ids = {row["id"] for row in cursor.fetchall()}

        if valid_ids != set(selected):
            cursor.close()
            conn.close()
            return jsonify(error="Invalid option"), 400

    cursor.execute("""
        INSERT INTO student_answers
        (attempt_id, question_id, selected_option_ids)
        VALUES (%s, %s, %s)

        ON DUPLICATE KEY UPDATE
        selected_option_ids=VALUES(selected_option_ids)
    """, (attempt["id"], qid, json.dumps(selected)))

    conn.commit()
    cursor.close()
    conn.close()

    return jsonify(saved=True)


# ---------------- TAB SWITCH LOG ----------------

# ---------------- TAB SWITCH LOG ----------------

@app.post("/exam/<token>/event")
def exam_event(token):

    assignment = get_assignment(token)

    if not assignment or assignment["status"] != "in_progress":
        return jsonify(ok=False, submitted=True), 410

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        UPDATE exam_attempts
        SET tab_switch_count = tab_switch_count + 1
        WHERE assignment_id = %s
          AND status = 'in_progress'
    """, (assignment["id"],))

    cursor.execute("""
        SELECT * FROM exam_attempts
        WHERE assignment_id = %s
    """, (assignment["id"],))

    attempt = cursor.fetchone()

    cursor.execute("""
        INSERT INTO activity_logs
        (assignment_id, event_type, details)
        VALUES (%s, %s, %s)
    """, (
        assignment["id"],
        "tab_switch",
        "Browser focus or visibility changed"
    ))

    count = attempt["tab_switch_count"] if attempt else 0

    conn.commit()
    cursor.close()
    conn.close()

    if count >= 3 and attempt and attempt["status"] == "in_progress":
        finalize_exam(assignment, attempt)

        return jsonify(
            ok=True,
            tab_switch_count=count,
            auto_submitted=True
        )

    return jsonify(
        ok=True,
        tab_switch_count=count,
        auto_submitted=False
    )


# ---------------- STUDENT RESULT ----------------

@app.route("/exam/<token>/result")
def student_result(token):

    assignment = get_assignment(token)

    if not assignment:
        return render_template("link_closed.html"), 404

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM results WHERE assignment_id=%s
    """, (assignment["id"],))

    result = cursor.fetchone()

    cursor.close()
    conn.close()

    if not result:
        return render_template("link_closed.html"), 410

    return render_template(
        "student_result.html",
        assignment=assignment,
        result=result
    )


# ---------------- ADMIN RESULTS ----------------

@app.route("/results")
@admin_required
def results():

    conn = db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            a.id AS assignment_id,
            s.id AS student_id,
            s.full_name,
            s.roll_no,
            s.class_name,
            s.division,
            e.title AS exam_title,
            e.subject,
            a.status AS assignment_status,
            a.duration_minutes,
            r.total_marks,
            r.obtained_marks,
            r.percentage,
            r.correct_count,
            r.incorrect_count,
            r.unanswered_count,
            r.time_taken_seconds,
            at.tab_switch_count,
            at.started_at,
            at.submitted_at

        FROM assignments a
        JOIN students s ON s.id = a.student_id
        JOIN exams e ON e.id = a.exam_id
        LEFT JOIN results r ON r.assignment_id = a.id
        LEFT JOIN exam_attempts at ON at.assignment_id = a.id

        ORDER BY a.id DESC
    """)

    rows = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "results.html",
        rows=rows,
        total_assignments=len(rows)
    )


# ---------------- EXCEL DOWNLOAD ----------------

@app.route("/results/export.xlsx")
@admin_required
def export_results():

    conn = db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT s.full_name, s.roll_no,
               s.class_name, s.division,
               e.title, a.status,
               r.total_marks, r.obtained_marks,
               r.percentage, r.correct_count,
               r.incorrect_count, r.unanswered_count

        FROM assignments a
        JOIN students s ON s.id=a.student_id
        JOIN exams e ON e.id=a.exam_id
        LEFT JOIN results r ON r.assignment_id=a.id
    """)

    rows = cursor.fetchall()
    headers = [column[0] for column in cursor.description]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Ryan Examination Results"

    sheet.append(headers)

    for row in rows:
        sheet.append(list(row))

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)

    response = make_response(output.getvalue())

    response.headers["Content-Type"] = (
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet"
    )

    response.headers["Content-Disposition"] = (
        "attachment; filename=Ryan_Exam_Results.xlsx"
    )

    cursor.close()
    conn.close()

    return response


# ---------------- CLEAR EXAMINATION DATA ----------------

@app.route("/admin/clear-data", methods=["POST"])
@admin_required
def clear_data():

    if request.form.get("confirm") != "CLEAR ALL EXAM DATA":

        flash("Confirmation incorrect. No data was deleted.", "error")

        return redirect(url_for("dashboard"))

    conn = db()
    cursor = conn.cursor()

    for table in [
        "activity_logs",
        "results",
        "student_answers",
        "exam_attempts",
        "assignments",
        "options",
        "questions",
        "exams",
        "students"
    ]:

        cursor.execute(f"DELETE FROM {table}")

    conn.commit()
    cursor.close()
    conn.close()

    flash("Examination data cleared successfully.", "success")

    return redirect(url_for("dashboard"))


# ---------------- DATABASE HEALTH ----------------

@app.route("/health")
def health():

    try:

        conn = db()
        cursor = conn.cursor()

        cursor.execute("SELECT 1")
        cursor.fetchone()

        cursor.close()
        conn.close()

        return jsonify(status="OK", database="Connected")

    except Exception:

        return jsonify(
            status="ERROR",
            database="Disconnected"
        ), 503


# ---------------- RUN APPLICATION ----------------

import os

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)

