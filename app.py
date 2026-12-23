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
import base64
import codecs
import json
import os
import re
import requests
import secrets
import shutil
import subprocess
import tempfile
import threading
import time

import firebase_admin
from firebase_admin import auth, credentials, firestore

from datetime import datetime, timezone
from functools import wraps

from flask import Flask, jsonify, request, g
from flask_cors import CORS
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

# Allow the frontend (VS Code Live Server) to call this backend.
# supports_credentials lets the browser send the login cookie.
CORS(
    app,
    origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "https://ai-project-mentor-4a9l.netlify.app"
    ],
    supports_credentials=False,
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
            jsonify(
                success=False,
                message="Invalid Firebase account details."
            ),
            400
        )

    if firestore_db is None:
        return None, (
            jsonify(
                success=False,
                message="Firestore is not configured."
            ),
            503
        )

    try:
        user_ref = firestore_db.collection("users").document(firebase_uid)

        # Read the existing profile without deleting existing fields
        user_snapshot = user_ref.get()

        existing_user = user_snapshot.to_dict() if user_snapshot.exists else {}

        name = (
            str(display_name or "").strip()
            or str(decoded_token.get("name") or "").strip()
            or str(existing_user.get("name") or "").strip()
        )

        user_data = {
            "uid": firebase_uid,
            "name": name,
            "email": email
        }

        # Merge preserves other existing Firestore fields
        user_ref.set(user_data, merge=True)

        user = {
            "id": firebase_uid,
            "name": name,
            "email": email
        }

        return user, None

    except Exception as error:
        print(
            f"[FIREBASE USER] Account processing failed: {error}",
            flush=True
        )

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

    return jsonify(
        success=True,
        message="Firebase account registered successfully.",
        user=user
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

    return jsonify(
        success=True,
        message="Firebase login successful.",
        user=user
    ), 200



def login_required(view):
    """Allow only users authenticated with Firebase."""
    @wraps(view)
    def wrapper(*args, **kwargs):

        decoded_token, error_response = verify_firebase_token()

        if error_response:
            return error_response

        firebase_uid = decoded_token.get("uid")

        if not firebase_uid:
            return jsonify(
                success=False,
                message="Invalid Firebase user."
            ), 401

        # Store authenticated user information for this request
        g.firebase_user = decoded_token
        g.firebase_uid = firebase_uid

        return view(*args, **kwargs)

    return wrapper

def clean_email(value):
    return str(value or "").strip().lower()


@app.route("/api/logout", methods=["POST"])
def logout():
    return jsonify(
        success=True,
        message="Logged out successfully."
    ), 200


@app.route("/api/me", methods=["GET"])
@login_required
def me():

    user, error = get_or_create_firebase_user(g.firebase_user)

    if error:
        return error

    return jsonify(
        logged_in=True,
        success=True,
        user=user
    ), 200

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
@login_required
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

    if run_session is None or run_session.user_id != g.firebase_uid:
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
        session_id = start_session(g.firebase_uid, workdir, exe)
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


def project_summary(project_id, project_data):
    return {
        "id": project_id,
        "name": project_data.get("name", ""),
        "language": project_data.get("language", "c"),
        "created_at": project_data.get("created_at", ""),
        "updated_at": project_data.get("updated_at", ""),
    }



def get_user_projects_ref():
    return (
        firestore_db.collection("users")
        .document(g.firebase_uid)
        .collection("projects")
    )


def firestore_timestamp_to_iso(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value or ""


@app.route("/api/projects", methods=["GET"])
@login_required
def list_projects():
    try:
        projects_ref = get_user_projects_ref()
        documents = projects_ref.order_by(
            "updated_at",
            direction=firestore.Query.DESCENDING
        ).stream()

        projects = []

        for document in documents:
            project_data = document.to_dict() or {}
            project_data["created_at"] = firestore_timestamp_to_iso(
                project_data.get("created_at")
            )
            project_data["updated_at"] = firestore_timestamp_to_iso(
                project_data.get("updated_at")
            )

            projects.append(project_summary(document.id, project_data))

        return jsonify(success=True, projects=projects)

    except Exception as error:
        print(f"[PROJECTS] List failed: {error}", flush=True)
        return jsonify(
            success=False,
            message="Unable to load projects."
        ), 500


@app.route("/api/projects", methods=["POST"])
@login_required
def create_project():
    data = request.get_json(silent=True) or {}

    name = clean_project_name(data.get("name"))
    code = data.get("code", "")
    language = str(data.get("language", "c")).lower()

    if not name:
        return jsonify(
            success=False,
            message="Please enter a project name."
        ), 400

    if len(name) > MAX_PROJECT_NAME_LENGTH:
        return jsonify(
            success=False,
            message=f"Project name is too long (max {MAX_PROJECT_NAME_LENGTH} characters)."
        ), 400

    if language not in ALLOWED_LANGUAGES:
        return jsonify(success=False, message="Unsupported language."), 400

    if not isinstance(code, str) or len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return jsonify(
            success=False,
            message=f"Code is too large (limit {MAX_CODE_BYTES} bytes)."
        ), 400

    try:
        projects_ref = get_user_projects_ref()
        existing_documents = projects_ref.stream()

        for document in existing_documents:
            existing_data = document.to_dict() or {}

            if existing_data.get("name", "").casefold() == name.casefold():
                return jsonify(
                    success=False,
                    exists=True,
                    existing_id=document.id,
                    message=f'A project named "{name}" already exists.'
                ), 409

        project_count = len(list(projects_ref.stream()))

        if project_count >= MAX_PROJECTS_PER_USER:
            return jsonify(
                success=False,
                message=f"Project limit reached ({MAX_PROJECTS_PER_USER}). Delete some projects first."
            ), 400

        now = datetime.now(timezone.utc)

        project_data = {
            "name": name,
            "language": language,
            "code": code,
            "created_at": now,
            "updated_at": now
        }

        new_project_ref = projects_ref.document()
        new_project_ref.set(project_data)

        return jsonify(
            success=True,
            message="Project saved.",
            project={
                "id": new_project_ref.id,
                "name": name,
                "language": language
            }
        ), 201

    except Exception as error:
        print(f"[PROJECTS] Create failed: {error}", flush=True)
        return jsonify(
            success=False,
            message="Unable to save project."
        ), 500


@app.route("/api/projects/<project_id>", methods=["GET"])
@login_required
def get_project(project_id):
    try:
        project_ref = get_user_projects_ref().document(project_id)
        document = project_ref.get()

        if not document.exists:
            return jsonify(
                success=False,
                message="Project not found."
            ), 404

        project_data = document.to_dict() or {}

        project_data["created_at"] = firestore_timestamp_to_iso(
            project_data.get("created_at")
        )
        project_data["updated_at"] = firestore_timestamp_to_iso(
            project_data.get("updated_at")
        )

        project = project_summary(document.id, project_data)
        project["code"] = project_data.get("code", "")

        return jsonify(success=True, project=project)

    except Exception as error:
        print(f"[PROJECTS] Get failed: {error}", flush=True)
        return jsonify(
            success=False,
            message="Unable to load project."
        ), 500


@app.route("/api/projects/<project_id>", methods=["PUT"])
@login_required
def update_project(project_id):
    data = request.get_json(silent=True) or {}
    code = data.get("code")

    if not isinstance(code, str) or len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return jsonify(
            success=False,
            message=f"Code is missing or too large (limit {MAX_CODE_BYTES} bytes)."
        ), 400

    try:
        project_ref = get_user_projects_ref().document(project_id)
        document = project_ref.get()

        if not document.exists:
            return jsonify(
                success=False,
                message="Project not found."
            ), 404

        project_ref.update({
            "code": code,
            "updated_at": datetime.now(timezone.utc)
        })

        project_data = document.to_dict() or {}

        return jsonify(
            success=True,
            message="Project saved.",
            project={
                "id": project_id,
                "name": project_data.get("name", ""),
                "language": project_data.get("language", "c")
            }
        )

    except Exception as error:
        print(f"[PROJECTS] Update failed: {error}", flush=True)
        return jsonify(
            success=False,
            message="Unable to update project."
        ), 500


@app.route("/api/projects/<project_id>", methods=["DELETE"])
@login_required
def delete_project(project_id):
    try:
        project_ref = get_user_projects_ref().document(project_id)
        document = project_ref.get()

        if not document.exists:
            return jsonify(
                success=False,
                message="Project not found."
            ), 404

        project_ref.delete()

        return jsonify(
            success=True,
            message="Project deleted."
        ), 200

    except Exception as error:
        print(f"[PROJECTS] Delete failed: {error}", flush=True)
        return jsonify(
            success=False,
            message="Unable to delete project."
        ), 500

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