from flask import Blueprint, jsonify, render_template

pages = Blueprint("pages", __name__)


@pages.get("/")
def index():
    return render_template("app.html")


@pages.get("/healthz")
def healthz():
    return jsonify(status="ok", app="MAEVON")
