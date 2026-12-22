from flask import Blueprint

bp = Blueprint("api", __name__, url_prefix="/api")

from . import documents, collections, chat, research, search, system  # noqa: E402,F401