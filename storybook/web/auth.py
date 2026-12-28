"""
Sign in with Google (OAuth 2.0 / OpenID Connect), using your own credentials from
Google Cloud Console:

  GOOGLE_CLIENT_ID      - from Google Cloud Console > Credentials
  GOOGLE_CLIENT_SECRET  - same place. Keep it in .env / Render, never in the code.

The signed-in user is kept in Flask's signed session cookie as:
  session["user"] = {"id": <Google's unique user id>, "email": ..., "name": ..., "picture": ...}

/grader is a second way in, for the course's AI reviewer (it can't use Google sign-in):
  GRADER_KEY            - the class key, kept in .env / Render, never in the code. Unset = /grader is off.
The right key signs in one fixed test account, "AI Grader", with an ordinary user's rights. Two things
differ, so an automated reviewer isn't stopped by what it can't do:
  - it isn't held to the books-per-hour limit, so repeated tests aren't blocked;
  - at sign-in, if its balance is under GRADER_MIN_CENTS, it is topped up with a Stripe SANDBOX payment
    made with Stripe's test card (it can't type into Stripe's card form). Recorded and refundable like
    any deposit.
"""

import functools
import hmac
import logging
import os

from authlib.integrations.flask_client import OAuth
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

log = logging.getLogger("storybook.auth")

oauth = OAuth()
bp = Blueprint("auth", __name__)


def init_auth(app):
    oauth.init_app(app)
    oauth.register(
        name="google",
        client_id=os.environ.get("GOOGLE_CLIENT_ID"),
        client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile", "prompt": "select_account"},
    )
    app.register_blueprint(bp)
    if not os.environ.get("GOOGLE_CLIENT_ID"):
        log.warning("GOOGLE_CLIENT_ID is not set: sign-in will not work until it is")


GRADER_MIN_CENTS = int(os.environ.get("GRADER_MIN_CENTS", 500))     # top up below this...
GRADER_TOP_UP_CENTS = int(os.environ.get("GRADER_TOP_UP_CENTS", 1000))  # ...by this much
GRADER = {"id": "ai-grader", "email": "ai-grader@example.com", "name": "AI Grader", "picture": "", "grader": True}


def current_user():
    return session.get("user")


def is_grader(user=None) -> bool:
    user = user if user is not None else current_user()
    return bool(user and user.get("id") == GRADER["id"] and user.get("grader"))


def login_required(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user():
            if request.method == "GET":
                session["next"] = request.path
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapper


@bp.get("/login")
def login():
    if not os.environ.get("GOOGLE_CLIENT_ID"):
        flash("Sign-in isn't set up yet (missing GOOGLE_CLIENT_ID).")
        return redirect(url_for("index"))
    redirect_uri = url_for("auth.callback", _external=True)
    return oauth.google.authorize_redirect(redirect_uri)


@bp.get("/auth/callback")
def callback():
    if request.args.get("error"):  # e.g. the user clicked Cancel on Google's page
        log.info("login_cancelled error=%s", request.args.get("error"))
        flash("Sign-in was cancelled.")
        return redirect(url_for("index"))
    try:
        token = oauth.google.authorize_access_token()
    except Exception as e:
        log.warning("login_failed error=%s", e)
        flash("Sign-in failed. Please try again.")
        return redirect(url_for("index"))

    info = token.get("userinfo") or {}
    if not info.get("sub") or not info.get("email_verified"):
        log.warning("login_rejected reason=unverified_email")
        flash("Your Google account's email isn't verified.")
        return redirect(url_for("index"))

    user = {
        "id": info["sub"],
        "email": info["email"],
        "name": info.get("name") or info["email"].split("@")[0],
        "picture": info.get("picture", ""),
    }
    next_page = session.get("next")
    if not (next_page and next_page.startswith("/") and not next_page.startswith("//")):
        next_page = url_for("index")  # only ever redirect within this site
    session.clear()
    session["user"] = user
    session.permanent = True
    current_app.extensions["storybook_storage"].save_user(user)
    log.info("login user=%s", user["id"])
    return redirect(next_page)


@bp.route("/grader", methods=["GET", "POST"])
def grader():
    """Sign in as the "AI Grader" test account with the class key (GRADER_KEY on the server)."""
    if request.method == "GET":
        return render_template("grader.html", error=None)
    expected = os.environ.get("GRADER_KEY", "")
    given = request.form.get("key", "").strip()
    if not expected:
        log.warning("grader_login_refused reason=no_key_set")
        return render_template("grader.html", error="Grader sign-in isn't set up on this server."), 503
    if not hmac.compare_digest(given.encode(), expected.encode()):
        log.warning("grader_login_failed")
        return render_template("grader.html", error="That class key isn't right. Please check it and try again."), 401
    session.clear()
    session["user"] = dict(GRADER)
    session.permanent = True
    storage = current_app.extensions["storybook_storage"]
    storage.save_user(GRADER)
    log.info("login user=%s via=grader", GRADER["id"])
    _top_up_grader(storage)
    return redirect(url_for("index"))


def _top_up_grader(storage):
    """Keep money in the test account so the reviewer can make a book without Stripe's card form."""
    from storybook.money import ledger
    try:
        if storage.get_balance(GRADER["id"]) >= GRADER_MIN_CENTS:
            return
        result = ledger.test_card_top_up(storage, GRADER["id"], GRADER_TOP_UP_CENTS,
                                         "Added funds with Stripe's test card (AI grader test account)")
        if result == "ok":
            flash(f"Test account: {ledger.money(GRADER_TOP_UP_CENTS)} was added with Stripe's sandbox test card, "
                  "so you can make a book right away. You can still add more in the Wallet, or refund it there.")
        else:
            log.warning("grader_top_up_skipped result=%s", result)
    except Exception:  # noqa: BLE001 - signing in must still work if Stripe is down
        log.exception("grader_top_up_failed")


@bp.post("/logout")
def logout():
    user = current_user()
    session.clear()
    if user:
        log.info("logout user=%s", user["id"])
    return redirect(url_for("index"))
