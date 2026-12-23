"""
AI Project Mentor - Backend (single file)

Contains:
  1. Login system   : /api/register, /api/login, /api/logout, /api/me  (SQLite, hashed passwords)
  2. C code runner  : /run  (GCC, logged-in users only). Programs run as live sessions, so
                      the user can type input in the terminal while the program is running
                      (/api/run/<id> to read output, /api/run/<id>/input to send input).
  3. Projects       : /api/projects  (save, list, open, update, delete - each user sees only their own)
  4. Forgot password: /api/forgot/request, /api/forgot/verify, /api/forgot/reset  (email OTP)

Modes for /run (sent by the frontend in the "mode" field):
  run       -> compile and run
  check     -> compile only with warnings turned on (-Wall -Wextra), do not run
  run_check -> compile with warnings, then run

WARNING: /run executes user code directly on your computer. Use for LOCAL
development only. Before putting this online, run code in a sandbox/container.
"""
import codecs
import hashlib
import hmac
import json
import os
import re
import requests
import secrets
import shutil
import smtplib
import sqlite3
import ssl
import subprocess
import tempfile
import threading
import time
from firebase_admin import auth
from contextlib import closing
from datetime import timedelta
from email.message import EmailMessage
from functools import wraps
import base64
import firebase_admin
from firebase_admin import credentials, firestore

from flask import Flask, jsonify, request, session
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# The database and secret key are stored OUTSIDE the website folder, in
# C:\Users\<you>\AI_Project_Mentor_data. This keeps them private and stops
# Live Server from refreshing the page every time the database changes.
DATA_DIR = os.path.join(os.path.expanduser("~"), "AI_Project_Mentor_data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "users.db")

app = Flask(__name__)

# =====================================================================
# FIREBASE INITIALIZATION
# =====================================================================

firebase_app = None
firestore_db = None


def initialize_firebase():
    global firebase_app, firestore_db

    firebase_key = os.environ.get("FIREBASE_SERVICE_ACCOUNT_BASE64")

    if not firebase_key:
        print("[FIREBASE] Credentials not configured. Firebase is disabled.")
        return

    try:
        service_account_info = json.loads(
            base64.b64decode(firebase_key).decode("utf-8")
        )

        if not firebase_admin._apps:
            credential = credentials.Certificate(service_account_info)
            firebase_app = firebase_admin.initialize_app(credential)
        else:
            firebase_app = firebase_admin.get_app()

        firestore_db = firestore.client(firebase_app)

        print("[FIREBASE] Connected successfully to Firestore.", flush=True)

    except Exception as error:
        print(
            f"[FIREBASE ERROR] {type(error).__name__}: {error}",
            flush=True
        )


initialize_firebase()


# =====================================================================
# SETTINGS
# =====================================================================

def load_secret_key():
    """The secret key signs the login cookie. It is created once and saved in
    secret.key (in DATA_DIR). Never share this file or upload it to GitHub."""
    env_key = os.environ.get("AI_MENTOR_SECRET")
    if env_key:
        return env_key
    key_path = os.path.join(DATA_DIR, "secret.key")
    if not os.path.exists(key_path):
        with open(key_path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(key_path) as f:
        return f.read().strip()


app.config["SECRET_KEY"] = load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True

is_production = os.environ.get("APP_ENV") == "production"

app.config["SESSION_COOKIE_SAMESITE"] = "None" if is_production else "Lax"
app.config["SESSION_COOKIE_SECURE"] = is_production

app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)

# Allow the frontend (VS Code Live Server) to call this backend.
# supports_credentials lets the browser send the login cookie.
CORS(
    app,
    origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "https://ai-project-mentor-4a9l.netlify.app"
    ],
    supports_credentials=True,
    allow_headers=[
        "Content-Type",
        "Authorization"
    ],
    methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS"
    ]
)

# =====================================================================
# DATABASE
# =====================================================================

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with closing(get_db()) as db:

        # Users table
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL DEFAULT '',
                email         TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # Safely add firebase_uid to existing users table
        user_columns = {
            row[1] for row in db.execute(
                "PRAGMA table_info(users)"
            ).fetchall()
        }

        if "firebase_uid" not in user_columns:
            db.execute(
                "ALTER TABLE users ADD COLUMN firebase_uid TEXT"
            )

        # Ensure each Firebase UID belongs to only one user
        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_firebase_uid
            ON users(firebase_uid)
        """)

        # Projects table
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                name       TEXT NOT NULL,
                language   TEXT NOT NULL DEFAULT 'c',
                code       TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """
        )

        # Password reset table
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS password_resets (
                email         TEXT PRIMARY KEY,
                otp_hash      TEXT,
                otp_expires   REAL,
                attempts      INTEGER NOT NULL DEFAULT 0,
                token_hash    TEXT,
                token_expires REAL
            )
            """
        )

        # One user cannot have two projects with the same name
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_projects_user_name "
            "ON projects(user_id, name COLLATE NOCASE)"
        )

        db.commit()


init_db()


# =====================================================================
# LOGIN SYSTEM
# =====================================================================

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
# =====================================================================
# FIREBASE TOKEN VERIFICATION
# =====================================================================

def verify_firebase_token():
    # Check whether Firebase is initialized
    if firestore_db is None:
        return None, (
            jsonify(success=False, message="Firebase is not configured."),
            503
        )

    # Get Firebase ID token from request header
    authorization = request.headers.get("Authorization", "")

    if not authorization.startswith("Bearer "):
        return None, (
            jsonify(success=False, message="Firebase token is missing."),
            401
        )

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        return None, (
            jsonify(success=False, message="Firebase token is empty."),
            401
        )

    # Verify token with Firebase
    try:
        decoded_token = auth.verify_id_token(token)
        return decoded_token, None

    except Exception:
        print("[FIREBASE AUTH] Token verification failed.", flush=True)

        return None, (
            jsonify(success=False, message="Invalid or expired Firebase token."),
            401
        )
        # =====================================================================
# FIREBASE USER - SQLITE CONNECTION
# =====================================================================

def get_or_create_firebase_user(decoded_token, display_name=""):

    firebase_uid = decoded_token.get("uid")
    email = (decoded_token.get("email") or "").strip().lower()

    if not firebase_uid or not EMAIL_RE.match(email):
        return None, (
            jsonify(success=False, message="Invalid Firebase account details."),
            400
        )

    name = (display_name or decoded_token.get("name") or "").strip()

    try:
        with closing(get_db()) as db:

            # Check whether this Firebase account already exists
            user = db.execute(
                """
                SELECT id, name, email, firebase_uid
                FROM users
                WHERE firebase_uid = ?
                """,
                (firebase_uid,)
            ).fetchone()

            if user:
                user = dict(user)

                # Update the name if one was provided
                if name:
                    db.execute(
                        "UPDATE users SET name = ? WHERE id = ?",
                        (name, user["id"])
                    )
                    db.commit()
                    user["name"] = name

            else:
                # Do not automatically link an old SQLite account
                existing_email = db.execute(
                    "SELECT id FROM users WHERE lower(email) = ?",
                    (email,)
                ).fetchone()

                if existing_email:
                    return None, (
                        jsonify(
                            success=False,
                            message=(
                                "An account with this email already exists. "
                                "Please use the existing login system."
                            )
                        ),
                        409
                    )

                # Create a compatibility record for this Firebase user
                db.execute(
                    """
                    INSERT INTO users (name, email, password_hash, firebase_uid)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        name,
                        email,
                        generate_password_hash(os.urandom(32).hex()),
                        firebase_uid
                    )
                )

                db.commit()

                user = db.execute(
                    """
                    SELECT id, name, email, firebase_uid
                    FROM users
                    WHERE firebase_uid = ?
                    """,
                    (firebase_uid,)
                ).fetchone()

                user = dict(user)

            # Store the user profile in Firestore
            firestore_db.collection("users").document(firebase_uid).set(
                {
                    "uid": firebase_uid,
                    "name": user["name"],
                    "email": user["email"],
                },
                merge=True
            )

            return user, None

    except Exception:
        print("[FIREBASE USER] Account processing failed.", flush=True)

        return None, (
            jsonify(
                success=False,
                message="Unable to process Firebase account."
            ),
            500
        )
        # =====================================================================
# FIREBASE REGISTRATION
# =====================================================================

@app.route("/api/firebase/register", methods=["POST"])
def firebase_register():

    decoded_token, error = verify_firebase_token()

    if error:
        return error

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()

    user, error = get_or_create_firebase_user(decoded_token, name)

    if error:
        return error

    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True

    return jsonify(
        success=True,
        message="Firebase account registered successfully.",
        user={
            "id": user["id"],
            "name": user["name"],
            "email": user["email"]
        }
    ), 201


# =====================================================================
# FIREBASE LOGIN / SESSION
# =====================================================================

@app.route("/api/firebase/session", methods=["POST"])
def firebase_session():

    decoded_token, error = verify_firebase_token()

    if error:
        return error

    user, error = get_or_create_firebase_user(decoded_token)

    if error:
        return error

    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True

    return jsonify(
        success=True,
        message="Firebase login successful.",
        user={
            "id": user["id"],
            "name": user["name"],
            "email": user["email"]
        }
    ), 200

# Simple brute-force protection: max failed logins per (IP, email) in a time window
MAX_FAILED_LOGINS = 5
LOCK_WINDOW_SECONDS = 300
_failed_logins = {}


def login_required(view):
    """Put @login_required under @app.route to allow only logged-in users."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(success=False, message="Please log in first."), 401
        return view(*args, **kwargs)
    return wrapper


def too_many_attempts(key):
    now = time.time()
    attempts = [t for t in _failed_logins.get(key, []) if now - t < LOCK_WINDOW_SECONDS]
    _failed_logins[key] = attempts
    return len(attempts) >= MAX_FAILED_LOGINS


def clean_email(value):
    return str(value or "").strip().lower()


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()[:50]
    email = clean_email(data.get("email"))
    password = str(data.get("password", ""))

    if not EMAIL_RE.match(email) or len(email) > 254:
        return jsonify(success=False, message="Please enter a valid email address."), 400
    if not (MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH):
        return jsonify(success=False,
                       message=f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters."), 400

    try:
        with closing(get_db()) as db:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password)),
            )
            db.commit()
            user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify(success=False, message="An account with this email already exists."), 409

    session.clear()
    session["user_id"] = user_id
    session.permanent = True
    return jsonify(success=True, message="Account created.",
                   user={"id": user_id, "name": name, "email": email}), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = clean_email(data.get("email"))
    password = str(data.get("password", ""))

    key = (request.remote_addr, email)
    if too_many_attempts(key):
        return jsonify(success=False,
                       message="Too many failed attempts. Please wait 5 minutes and try again."), 429

    with closing(get_db()) as db:
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    # Same message for "no such email" and "wrong password" (does not reveal which)
    if user is None or not check_password_hash(user["password_hash"], password):
        _failed_logins.setdefault(key, []).append(time.time())
        return jsonify(success=False, message="Invalid email or password."), 401

    _failed_logins.pop(key, None)
    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True
    return jsonify(success=True, message="Login successful.",
                   user={"id": user["id"], "name": user["name"], "email": user["email"]})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(success=True, message="Logged out.")


@app.route("/api/me", methods=["GET"])
def me():
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify(logged_in=False), 401
    with closing(get_db()) as db:
        user = db.execute("SELECT id, name, email FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        session.clear()
        return jsonify(logged_in=False), 401
    return jsonify(logged_in=True, user=dict(user))


# =====================================================================
# FORGOT PASSWORD (6-digit OTP sent by email)
#
# Step 1  /api/forgot/request : user gives an email  -> OTP is emailed
# Step 2  /api/forgot/verify  : user gives the OTP   -> a short-lived reset token is returned
# Step 3  /api/forgot/reset   : email + token + new password -> password changed, user logged in
#
# Safety rules: OTP expires in 10 minutes, max 5 wrong tries, OTP and token are stored
# hashed, and the messages never reveal whether an email has an account.
# =====================================================================

OTP_LENGTH = 6
OTP_VALID_SECONDS = 600          # 10 minutes
OTP_MAX_WRONG_TRIES = 5
RESET_TOKEN_VALID_SECONDS = 600  # time allowed to type the new password after verifying
OTP_RESEND_SECONDS = 60          # wait between two OTP requests for the same email
OTP_MAX_REQUESTS = 3             # max OTP requests per email in the window below
OTP_REQUEST_WINDOW = 600

MAIL_CONFIG_PATH = os.path.join(BASE_DIR, "mail_config.json")
_otp_requests = {}


def hash_secret(value):
    """Keyed hash, so OTPs and tokens are never stored as plain text."""
    return hmac.new(app.config["SECRET_KEY"].encode(), str(value).encode(), hashlib.sha256).hexdigest()


def load_mail_config():
    """Reads mail_config.json. Returns None if the file does not exist (test mode)."""
    if not os.path.exists(MAIL_CONFIG_PATH):
        return None
    try:
        with open(MAIL_CONFIG_PATH, encoding="utf-8") as f:
            config = json.load(f)
        if not config.get("username") or not config.get("app_password"):
            return None
        config.setdefault("smtp_server", "smtp.gmail.com")
        config.setdefault("smtp_port", 587)
        config.setdefault("from_name", "AI Project Mentor")
        return config
    except (OSError, ValueError):
        print("[EMAIL ERROR] mail_config.json could not be read. Check its format.")
        return None


def send_otp_email(to_email, otp):
    api_key = os.getenv("BREVO_API_KEY")
    sender_email = os.getenv("BREVO_SENDER_EMAIL")

    if not api_key or not sender_email:
        print("[EMAIL ERROR] Brevo environment variables are missing.", flush=True)
        return False

    url = "https://api.brevo.com/v3/smtp/email"

    headers = {
        "accept": "application/json",
        "api-key": api_key,
        "content-type": "application/json"
    }

    payload = {
        "sender": {
            "name": "AI Project Mentor",
            "email": sender_email
        },
        "to": [
            {
                "email": to_email
            }
        ],
        "subject": "Your AI Project Mentor verification code",
        "textContent": (
            f"Your AI Project Mentor OTP is: {otp}\n\n"
            "It is valid for 10 minutes. Do not share it with anyone.\n"
            "If you did not request a password reset, ignore this email."
        )
    }

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=20
        )

        if response.status_code == 201:
            print("[EMAIL] OTP email sent successfully.", flush=True)
            return True

        print(
            f"[EMAIL ERROR] Brevo returned status {response.status_code}.",
            flush=True
        )
        return False

    except Exception as error:
        print("[EMAIL ERROR] Could not send OTP email:", error, flush=True)
        return False

@app.route("/api/forgot/request", methods=["POST"])
def forgot_request():
    data = request.get_json(silent=True) or {}
    email = clean_email(data.get("email"))

    if not EMAIL_RE.match(email) or len(email) > 254:
        return jsonify(success=False, message="Please enter a valid email address."), 400

    # Limits are counted per email whether or not the account exists (reveals nothing)
    now = time.time()
    recent = [t for t in _otp_requests.get(email, []) if now - t < OTP_REQUEST_WINDOW]
    if recent and now - recent[-1] < OTP_RESEND_SECONDS:
        wait = int(OTP_RESEND_SECONDS - (now - recent[-1])) + 1
        return jsonify(success=False,
                       message=f"Please wait {wait} seconds before requesting another OTP."), 429
    if len(recent) >= OTP_MAX_REQUESTS:
        return jsonify(success=False,
                       message="Too many OTP requests. Please try again after 10 minutes."), 429
    recent.append(now)
    _otp_requests[email] = recent

    otp = None
    with closing(get_db()) as db:
        user = db.execute(
    """
    SELECT id
    FROM users
    WHERE lower(email) = ?
    AND firebase_uid IS NULL
    """,
    (email,)
).fetchone()
        if user:
            otp = f"{secrets.randbelow(10 ** OTP_LENGTH):0{OTP_LENGTH}d}"
            db.execute(
                "INSERT OR REPLACE INTO password_resets "
                "(email, otp_hash, otp_expires, attempts, token_hash, token_expires) "
                "VALUES (?, ?, ?, 0, NULL, NULL)",
                (email, hash_secret(f"{email}:{otp}"), now + OTP_VALID_SECONDS),
            )
            db.commit()

    if otp is not None:
        send_otp_email(email, otp)

    # Same answer whether or not the account exists
    return jsonify(success=True,
                   message="If an account exists for this email, a 6-digit OTP has been sent.")


@app.route("/api/forgot/verify", methods=["POST"])
def forgot_verify():
    data = request.get_json(silent=True) or {}
    email = clean_email(data.get("email"))
    otp = str(data.get("otp", "")).strip()

    if not re.fullmatch(r"\d{%d}" % OTP_LENGTH, otp):
        return jsonify(success=False, message=f"Please enter the {OTP_LENGTH}-digit OTP."), 400

    invalid = (jsonify(success=False,
                       message="Invalid or expired OTP. Check the code or request a new one."), 400)
    now = time.time()

    with closing(get_db()) as db:

        legacy_user = db.execute(
            """
            SELECT id
            FROM users
            WHERE lower(email) = ?
            AND firebase_uid IS NULL
            """,
            (email,)
        ).fetchone()

        if legacy_user is None:
            return invalid

        row = db.execute(
            "SELECT * FROM password_resets WHERE email = ?",
            (email,)
        ).fetchone()
    
        if row is None or row["otp_hash"] is None or now > row["otp_expires"]:
            return invalid

        if row["attempts"] >= OTP_MAX_WRONG_TRIES:
            db.execute("DELETE FROM password_resets WHERE email = ?", (email,))
            db.commit()
            return invalid

        if not hmac.compare_digest(row["otp_hash"], hash_secret(f"{email}:{otp}")):
            attempts = row["attempts"] + 1
            if attempts >= OTP_MAX_WRONG_TRIES:
                db.execute("DELETE FROM password_resets WHERE email = ?", (email,))
            else:
                db.execute("UPDATE password_resets SET attempts = ? WHERE email = ?", (attempts, email))
            db.commit()
            return invalid

        # Correct OTP: it can never be used again; hand out a short-lived reset token
        token = secrets.token_urlsafe(32)
        db.execute(
            "UPDATE password_resets SET otp_hash = NULL, otp_expires = NULL, attempts = 0, "
            "token_hash = ?, token_expires = ? WHERE email = ?",
            (hash_secret(f"{email}:{token}"), now + RESET_TOKEN_VALID_SECONDS, email),
        )
        db.commit()

    return jsonify(success=True, message="OTP verified.", reset_token=token)


@app.route("/api/forgot/reset", methods=["POST"])
def forgot_reset():
    data = request.get_json(silent=True) or {}
    email = clean_email(data.get("email"))
    token = str(data.get("token", ""))
    password = str(data.get("password", ""))

    if not (MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH):
        return jsonify(success=False,
                       message=f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters."), 400

    expired = (jsonify(success=False,
                       message="Your reset session has expired. Please start again."), 400)
    now = time.time()

    with closing(get_db()) as db:
        row = db.execute("SELECT * FROM password_resets WHERE email = ?", (email,)).fetchone()
        if (row is None or row["token_hash"] is None or now > row["token_expires"]
                or not hmac.compare_digest(row["token_hash"], hash_secret(f"{email}:{token}"))):
            return expired

        user = db.execute(
            """
            SELECT id, name, email
            FROM users
            WHERE lower(email) = ?
            AND firebase_uid IS NULL
            """,
            (email,)
        ).fetchone()
        if user is None:
            return expired

        db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                   (generate_password_hash(password), user["id"]))
        db.execute("DELETE FROM password_resets WHERE email = ?", (email,))  # token works only once
        db.commit()

    # Clear any login lock-out for this email, then log the user in
    for key in [k for k in _failed_logins if k[1] == email]:
        _failed_logins.pop(key, None)
    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True
    return jsonify(success=True, message="Password changed.",
                   user={"id": user["id"], "name": user["name"], "email": user["email"]})


# =====================================================================
# JDOODLE COMPILER AUTHENTICATION
# =====================================================================

@app.route("/api/compiler/token", methods=["POST"])
@login_required
def compiler_token():
    client_id = os.environ.get("JDOODLE_CLIENT_ID")
    client_secret = os.environ.get("JDOODLE_CLIENT_SECRET")

    if not client_id or not client_secret:
        return jsonify(
            success=False,
            message="Compiler credentials are not configured."
        ), 503

    try:
        response = requests.post(
            "https://api.jdoodle.com/v1/auth-token",
            json={
                "clientId": client_id,
                "clientSecret": client_secret
            },
            timeout=15
        )

        if response.status_code != 200:
            return jsonify(
                success=False,
                message="Unable to connect to the compiler service."
            ), 502

        token = response.text.strip()

        return jsonify(
            success=True,
            token=token
        )

    except requests.RequestException:
        return jsonify(
            success=False,
            message="Compiler service is temporarily unavailable."
        ), 503

# =====================================================================
# C CODE RUNNER
# =====================================================================

MAX_CODE_BYTES = 50_000      # source code size limit
MAX_STDIN_BYTES = 10_000     # program input size limit
COMPILE_TIMEOUT = 10         # seconds
MAX_OUTPUT_CHARS = 20_000    # stop huge outputs from flooding the browser

VALID_MODES = {"run", "check", "run_check"}


def trim(text):
    if text and len(text) > MAX_OUTPUT_CHARS:
        return text[:MAX_OUTPUT_CHARS] + "\n...[output truncated]"
    return text or ""


def reply(success, stage, output="", errors="", warnings="", exit_code=None,
          message="", status=200, session_id=None):
    return jsonify(
        success=success,
        stage=stage,
        output=output,
        errors=errors,
        warnings=warnings,
        exit_code=exit_code,
        message=message,
        session_id=session_id,
    ), status


@app.route("/")
def home():
    return "AI Project Mentor Backend is Running!"

# =====================================================================
# FIREBASE CONNECTION TEST
# =====================================================================

@app.route("/api/firebase-test", methods=["GET"])
def firebase_test():
    if firestore_db is None:
        return jsonify(
            success=False,
            message="Firebase is not configured or connection failed."
        ), 503

    try:
        test_ref = firestore_db.collection(
            "connection_tests"
        ).document("backend_test")

        test_ref.set({
            "status": "connected",
            "tested_at": firestore.SERVER_TIMESTAMP
        })

        document = test_ref.get()

        if document.exists:
            return jsonify(
                success=True,
                message="Firebase Firestore connected successfully!"
            )

        return jsonify(
            success=False,
            message="Firebase document verification failed."
        ), 500

    except Exception:
        print("[FIREBASE ERROR] Firestore test failed.", flush=True)

        return jsonify(
            success=False,
            message="Unable to communicate with Firestore."
        ), 500


# ---------------------------------------------------------------------
# Live run sessions: the program keeps running while the user types input
# in the browser terminal. Output is collected by background threads and
# the browser asks for new output every fraction of a second.
# ---------------------------------------------------------------------

RUN_IDLE_TIMEOUT = 60        # seconds with no output and no input -> program is stopped
SESSION_KEEP_SECONDS = 30    # finished sessions stay briefly so the browser can read the end
MAX_LIVE_SESSIONS = 20
MAX_INPUT_LINE_CHARS = 1000

_sessions = {}
_sessions_lock = threading.Lock()

# Makes stdout unbuffered, so prompts like printf("Enter a number: ") appear at once
# (without this, a program writing to a pipe shows its text only when it ends).
UNBUFFER_C = """#include <stdio.h>
__attribute__((constructor)) static void ai_mentor_unbuffer_stdout(void) {
    setvbuf(stdout, NULL, _IONBF, 0);
}
"""


class RunSession:
    def __init__(self, user_id, workdir, proc):
        self.user_id = user_id
        self.workdir = workdir
        self.proc = proc
        self.chunks = []              # [{"stream": "out" or "err", "text": "..."}]
        self.chars = 0
        self.stdin_bytes = 0
        self.lock = threading.Lock()
        self.last_activity = time.time()
        self.finished = False
        self.exit_code = None
        self.readers = []

    def kill(self):
        try:
            self.proc.kill()
        except OSError:
            pass

    def add(self, stream, text):
        text = text.replace("\r", "")
        if not text:
            return
        too_much = False
        with self.lock:
            if self.chars >= MAX_OUTPUT_CHARS:
                return
            room = MAX_OUTPUT_CHARS - self.chars
            if len(text) > room:
                text = text[:room]
                too_much = True
            self.chunks.append({"stream": stream, "text": text})
            self.chars += len(text)
            if too_much:
                self.chunks.append({"stream": "err",
                                    "text": "\n...[output limit reached - program stopped]\n"})
            self.last_activity = time.time()
        if too_much:
            self.kill()


def _reader(run_session, pipe, stream_name):
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    try:
        while True:
            data = pipe.read1(4096)
            if not data:
                break
            run_session.add(stream_name, decoder.decode(data))
        run_session.add(stream_name, decoder.decode(b"", final=True))
    except (OSError, ValueError):
        pass


def _monitor(session_id, run_session):
    # Wait for the program to end, or stop it if nothing happens for too long
    while run_session.proc.poll() is None:
        time.sleep(0.2)
        if time.time() - run_session.last_activity > RUN_IDLE_TIMEOUT:
            run_session.add("err", f"\n[Stopped: no activity for {RUN_IDLE_TIMEOUT} seconds]\n")
            run_session.kill()
            break
    run_session.proc.wait()
    for t in run_session.readers:
        t.join(timeout=2)
    with run_session.lock:
        run_session.exit_code = run_session.proc.returncode
        run_session.finished = True
    try:
        run_session.proc.stdin.close()
    except (OSError, ValueError):
        pass
    shutil.rmtree(run_session.workdir, ignore_errors=True)
    time.sleep(SESSION_KEEP_SECONDS)
    with _sessions_lock:
        _sessions.pop(session_id, None)


def start_session(user_id, workdir, exe):
    """Starts the compiled program and returns the session id (or None if the server is busy)."""
    with _sessions_lock:
        # A new run stops the same user's earlier program
        for old in _sessions.values():
            if old.user_id == user_id and not old.finished:
                old.kill()
        if sum(1 for x in _sessions.values() if not x.finished) >= MAX_LIVE_SESSIONS:
            return None

    proc = subprocess.Popen(
        [exe], cwd=workdir,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    run_session = RunSession(user_id, workdir, proc)
    session_id = secrets.token_urlsafe(16)

    for pipe, name in ((proc.stdout, "out"), (proc.stderr, "err")):
        t = threading.Thread(target=_reader, args=(run_session, pipe, name), daemon=True)
        t.start()
        run_session.readers.append(t)

    with _sessions_lock:
        _sessions[session_id] = run_session
    threading.Thread(target=_monitor, args=(session_id, run_session), daemon=True).start()
    return session_id


def get_owned_session(session_id):
    with _sessions_lock:
        run_session = _sessions.get(session_id)
    if run_session is None or run_session.user_id != session.get("user_id"):
        return None
    return run_session


@app.route("/run", methods=["POST"])
@login_required
def run_code():
    if os.environ.get("APP_ENV") == "production":
        return reply(
            False,
            "request",
            errors="The online C compiler is temporarily unavailable.",
            status=503
        )

    data = request.get_json(silent=True)
    if not data:
        return reply(False, "request",
                     errors="Send JSON with 'code' (and optional 'language', 'mode').",
                     status=400)

    language = str(data.get("language", "c")).lower()
    mode = str(data.get("mode", "run")).lower()
    code = data.get("code", "")

    if language != "c":
        return reply(False, "request",
                     errors=f"Language '{language}' is not supported yet. Only C is available.",
                     status=400)
    if mode not in VALID_MODES:
        return reply(False, "request", errors=f"Unknown mode '{mode}'.", status=400)
    if not isinstance(code, str) or not code.strip():
        return reply(False, "request", errors="No code provided.", status=400)
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return reply(False, "request",
                     errors=f"Code is too large (limit {MAX_CODE_BYTES} bytes).", status=400)

    workdir = tempfile.mkdtemp(prefix="aimentor_")
    keep_folder = False   # the folder is kept only while a program is running from it
    try:
        src = os.path.join(workdir, "main.c")
        helper = os.path.join(workdir, "unbuffer.c")
        exe = os.path.join(workdir, "main.exe" if os.name == "nt" else "main")

        with open(src, "w", encoding="utf-8") as f:
            f.write(code)

        # ---- Step 1: compile ----
        command = ["gcc", src]
        if mode != "check":
            with open(helper, "w", encoding="utf-8") as f:
                f.write(UNBUFFER_C)
            command.append(helper)
        command += ["-o", exe]
        if mode in ("check", "run_check"):
            command += ["-Wall", "-Wextra"]
        command.append("-lm")  # link math library (math.h)

        try:
            compiled = subprocess.run(
                command,
                capture_output=True, text=True, errors="replace",
                timeout=COMPILE_TIMEOUT, cwd=workdir,
            )
        except FileNotFoundError:
            return reply(False, "compile",
                         errors="GCC was not found. Check that it is installed and in PATH.",
                         status=500)
        except subprocess.TimeoutExpired:
            return reply(False, "compile", errors="Compilation timed out.")

        if compiled.returncode != 0:
            return reply(False, "compile", errors=trim(compiled.stderr))

        warnings = trim(compiled.stderr)  # on success, stderr holds only warnings

        if mode == "check":
            msg = "" if warnings else "No errors or warnings found."
            return reply(True, "check", warnings=warnings, message=msg)

        # ---- Step 2: start the program (the browser then reads output / sends input) ----
        session_id = start_session(session["user_id"], workdir, exe)
        if session_id is None:
            return reply(False, "request",
                         errors="The server is busy running other programs. Try again in a moment.",
                         status=503)
        keep_folder = True
        return reply(True, "run", warnings=warnings, session_id=session_id)
    finally:
        if not keep_folder:
            shutil.rmtree(workdir, ignore_errors=True)


@app.route("/api/run/<session_id>", methods=["GET"])
@login_required
def run_output(session_id):
    run_session = get_owned_session(session_id)
    if run_session is None:
        return jsonify(success=False, message="This program session was not found."), 404
    since = max(request.args.get("since", 0, type=int), 0)
    with run_session.lock:
        chunks = run_session.chunks[since:]
        next_index = len(run_session.chunks)
        finished = run_session.finished
        exit_code = run_session.exit_code
    return jsonify(success=True, chunks=chunks, next=next_index,
                   finished=finished, exit_code=exit_code)


@app.route("/api/run/<session_id>/input", methods=["POST"])
@login_required
def run_input(session_id):
    run_session = get_owned_session(session_id)
    if run_session is None:
        return jsonify(success=False, message="This program session was not found."), 404

    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not isinstance(text, str) or len(text) > MAX_INPUT_LINE_CHARS:
        return jsonify(success=False,
                       message=f"Input must be text of at most {MAX_INPUT_LINE_CHARS} characters."), 400

    payload = (text + "\n").encode("utf-8")
    with run_session.lock:
        if run_session.finished or run_session.proc.poll() is not None:
            return jsonify(success=False, message="The program has already finished."), 409
        if run_session.stdin_bytes + len(payload) > MAX_STDIN_BYTES:
            return jsonify(success=False, message="Too much input for one run."), 400
        run_session.stdin_bytes += len(payload)
    try:
        run_session.proc.stdin.write(payload)
        run_session.proc.stdin.flush()
    except (BrokenPipeError, OSError, ValueError):
        return jsonify(success=False, message="The program has already finished."), 409

    run_session.last_activity = time.time()
    return jsonify(success=True)


@app.route("/api/run/<session_id>/stop", methods=["POST"])
@login_required
def run_stop(session_id):
    run_session = get_owned_session(session_id)
    if run_session is None:
        return jsonify(success=False, message="This program session was not found."), 404
    run_session.kill()
    return jsonify(success=True)


# =====================================================================
# PROJECTS (save / list / open / update / delete)
# Every query includes user_id, so a user can only touch their own projects.
# =====================================================================

MAX_PROJECT_NAME_LENGTH = 100
MAX_PROJECTS_PER_USER = 200
ALLOWED_LANGUAGES = {"c"}   # add more here when new languages are supported


def clean_project_name(value):
    # collapse spaces/tabs and remove control characters
    name = re.sub(r"\s+", " ", str(value or "")).strip()
    name = "".join(ch for ch in name if ch.isprintable())
    return name


def project_summary(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "language": row["language"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@app.route("/api/projects", methods=["GET"])
@login_required
def list_projects():
    with closing(get_db()) as db:
        rows = db.execute(
            "SELECT id, name, language, created_at, updated_at FROM projects "
            "WHERE user_id = ? ORDER BY updated_at DESC, id DESC",
            (session["user_id"],),
        ).fetchall()
    return jsonify(success=True, projects=[project_summary(r) for r in rows])


@app.route("/api/projects", methods=["POST"])
@login_required
def create_project():
    data = request.get_json(silent=True) or {}
    name = clean_project_name(data.get("name"))
    code = data.get("code", "")
    language = str(data.get("language", "c")).lower()

    if not name:
        return jsonify(success=False, message="Please enter a project name."), 400
    if len(name) > MAX_PROJECT_NAME_LENGTH:
        return jsonify(success=False,
                       message=f"Project name is too long (max {MAX_PROJECT_NAME_LENGTH} characters)."), 400
    if language not in ALLOWED_LANGUAGES:
        return jsonify(success=False, message="Unsupported language."), 400
    if not isinstance(code, str) or len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return jsonify(success=False,
                       message=f"Code is too large (limit {MAX_CODE_BYTES} bytes)."), 400

    user_id = session["user_id"]
    with closing(get_db()) as db:
        existing = db.execute(
            "SELECT id FROM projects WHERE user_id = ? AND name = ? COLLATE NOCASE",
            (user_id, name),
        ).fetchone()
        if existing:
            return jsonify(success=False, exists=True, existing_id=existing["id"],
                           message=f'A project named "{name}" already exists.'), 409

        count = db.execute("SELECT COUNT(*) FROM projects WHERE user_id = ?", (user_id,)).fetchone()[0]
        if count >= MAX_PROJECTS_PER_USER:
            return jsonify(success=False,
                           message=f"Project limit reached ({MAX_PROJECTS_PER_USER}). Delete some projects first."), 400

        cur = db.execute(
            "INSERT INTO projects (user_id, name, language, code) VALUES (?, ?, ?, ?)",
            (user_id, name, language, code),
        )
        db.commit()
        project_id = cur.lastrowid

    return jsonify(success=True, message="Project saved.",
                   project={"id": project_id, "name": name, "language": language}), 201


@app.route("/api/projects/<int:project_id>", methods=["GET"])
@login_required
def get_project(project_id):
    with closing(get_db()) as db:
        row = db.execute(
            "SELECT * FROM projects WHERE id = ? AND user_id = ?",
            (project_id, session["user_id"]),
        ).fetchone()
    if row is None:
        return jsonify(success=False, message="Project not found."), 404
    project = project_summary(row)
    project["code"] = row["code"]
    return jsonify(success=True, project=project)


@app.route("/api/projects/<int:project_id>", methods=["PUT"])
@login_required
def update_project(project_id):
    data = request.get_json(silent=True) or {}
    code = data.get("code")
    if not isinstance(code, str) or len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return jsonify(success=False,
                       message=f"Code is missing or too large (limit {MAX_CODE_BYTES} bytes)."), 400

    with closing(get_db()) as db:
        cur = db.execute(
            "UPDATE projects SET code = ?, updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND user_id = ?",
            (code, project_id, session["user_id"]),
        )
        db.commit()
        if cur.rowcount == 0:
            return jsonify(success=False, message="Project not found."), 404
        row = db.execute("SELECT id, name, language FROM projects WHERE id = ?", (project_id,)).fetchone()

    return jsonify(success=True, message="Project saved.",
                   project={"id": row["id"], "name": row["name"], "language": row["language"]})


@app.route("/api/projects/<int:project_id>", methods=["DELETE"])
@login_required
def delete_project(project_id):
    with closing(get_db()) as db:
        cur = db.execute(
            "DELETE FROM projects WHERE id = ? AND user_id = ?",
            (project_id, session["user_id"]),
        )
        db.commit()
    if cur.rowcount == 0:
        return jsonify(success=False, message="Project not found."), 404
    return jsonify(success=True, message="Project deleted.")


# =====================================================================
# START THE SERVER
# =====================================================================

if __name__ == "__main__":
    # debug=True is fine locally; never use it in production
    app.run(host="127.0.0.1", port=5000, debug=True)
    
    # =====================================================================
# GCC VERIFICATION ENDPOINT
# =====================================================================

@app.route("/check-gcc")
def check_gcc():
    gcc_path = shutil.which("gcc")

    if not gcc_path:
        return {"gcc": "Not installed"}

    result = subprocess.run(
        ["gcc", "--version"],
        capture_output=True,
        text=True
    )

    return {
        "gcc": "Installed",
        "path": gcc_path,
        "version": result.stdout.splitlines()[0]
    }


# =====================================================================
# START THE SERVER
# =====================================================================

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)