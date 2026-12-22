from datetime import datetime, timezone
from functools import wraps
import hmac
import os

from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash

from .db import get_db

auth = Blueprint("auth", __name__, url_prefix="/api/auth")


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None

    return get_db().execute(
        """SELECT id, username, email, role, is_active, usage_limit
           FROM users WHERE id = ?""",
        (user_id,)
    ).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or not user["is_active"]:
            return jsonify(error="Login required"), 401
        return fn(*args, **kwargs)
    return wrapper


@auth.post("/register")
def register():
    data = request.get_json(silent=True) or {}
    setup_token = str(data.get("setup_token", ""))
    expected_token = os.environ.get("MAEVON_ADMIN_SETUP_TOKEN", "")

    if not expected_token or not hmac.compare_digest(setup_token, expected_token):
        return jsonify(error="Administrator setup is not authorized."), 403

    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone():
        return jsonify(error="Administrator is already set up."), 403

    username = str(data.get("username", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if len(username) < 3 or len(password) < 12 or "@" not in email:
        return jsonify(error="Use a username of at least 3 characters, a valid email and a password of at least 12 characters."), 400

    try:
        cur = db.execute(
            """INSERT INTO users
               (username, email, password_hash, role, created_at)
               VALUES (?, ?, ?, 'admin', ?)""",
            (
                username,
                email,
                generate_password_hash(password),
                datetime.now(timezone.utc).isoformat()
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        return jsonify(error="Username or email already exists."), 409

    session.clear()
    session["user_id"] = cur.lastrowid
    return jsonify(ok=True, role="admin"), 201


@auth.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    identity = str(data.get("identity", "")).strip()

    user = get_db().execute(
        "SELECT * FROM users WHERE username = ? OR email = ?",
        (identity, identity)
    ).fetchone()

    if (
        not user
        or not check_password_hash(user["password_hash"], str(data.get("password", "")))
        or not user["is_active"]
    ):
        return jsonify(error="Invalid login details."), 401

    session.clear()
    session["user_id"] = user["id"]
    return jsonify(ok=True, role=user["role"])


@auth.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@auth.get("/me")
@login_required
def me():
    user = current_user()
    return jsonify(
        id=user["id"],
        username=user["username"],
        email=user["email"],
        role=user["role"]
    )