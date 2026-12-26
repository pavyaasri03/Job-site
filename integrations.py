"""Single-user server integrations. No requests at import time."""
import base64
import json
import os
import re
import secrets
import tempfile
import time
from email.message import EmailMessage
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

TOKEN = Path(__file__).resolve().parent / "private" / "gmail.refresh"
SCOPE = "https://www.googleapis.com/auth/gmail.send"
_pending = {}
_lock = Lock()


def _env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Configure {name} first.")
    return value


class _BlockRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _post(url, data, headers=None):
    try:
        req = Request(url, data, headers or {})
        with build_opener(_BlockRedirect).open(req, timeout=20) as response:
            return json.loads(response.read() or b"{}")
    except Exception:
        raise RuntimeError("Service request failed. Check configuration and authorization. Verify delivery before retrying.") from None


def google_url():
    _env("GOOGLE_CLIENT_SECRET")
    state = secrets.token_urlsafe(32)
    fields = dict(client_id=_env("GOOGLE_CLIENT_ID"), response_type="code",
                  scope=SCOPE, redirect_uri=_env("GOOGLE_REDIRECT_URI"),
                  access_type="offline", prompt="consent", state=state)
    with _lock:
        _pending.clear()
        _pending[state] = time.monotonic() + 600
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(fields)


def _exchange(**fields):
    fields.update(client_id=_env("GOOGLE_CLIENT_ID"), client_secret=_env("GOOGLE_CLIENT_SECRET"))
    return _post("https://oauth2.googleapis.com/token", urlencode(fields).encode())


def callback(params):
    with _lock:
        expiry = _pending.pop(params.get("state"), None)
    if not expiry or expiry <= time.monotonic() or not params.get("code"):
        raise ValueError("Google authorization cancelled or expired. Reconnect Gmail.")
    result = _exchange(code=params["code"], grant_type="authorization_code",
                       redirect_uri=_env("GOOGLE_REDIRECT_URI"))
    if not result.get("refresh_token") or SCOPE not in result.get("scope", SCOPE).split():
        raise ValueError("Authorize Gmail sending with offline access.")
    TOKEN.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=TOKEN.parent, delete=False, mode="w") as f:
        f.write(result["refresh_token"])
    os.replace(f.name, TOKEN)


def connected():
    """Local credential presence only. Google can revoke access at any time."""
    return TOKEN.is_file() and TOKEN.stat().st_size > 0


def alert(subject, body):
    address = _env("ALERT_EMAIL_TO")
    if not re.fullmatch(r"[^@,;<>\s]+@[^@,;<>\s]+", address) or re.search(r"[\r\n]", subject):
        raise ValueError("Invalid alert headers.")
    if not connected():
        raise ValueError("Connect Gmail first.")
    msg = EmailMessage()
    msg["To"] = address
    msg["Subject"] = subject
    msg.set_content(body)
    token = _exchange(grant_type="refresh_token", refresh_token=TOKEN.read_text()).get("access_token")
    if not token:
        raise RuntimeError("Reconnect Gmail.")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    result = _post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                   json.dumps({"raw": raw}).encode(),
                   {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    if not result.get("id"):
        raise RuntimeError("Delivery unconfirmed. Check Sent before retrying.")
    return result["id"]


def sync(jobs):
    if not jobs:
        return 0
    base = _env("SUPABASE_URL").rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", base):
        raise ValueError("Use your HTTPS Supabase project URL.")
    rows = [{k: job[k] for k in ("id", "url", "title", "company", "status")} for job in jobs]
    _post(base + "/rest/v1/careeros_jobs?on_conflict=id", json.dumps(rows).encode(),
          {"apikey": _env("SUPABASE_SECRET_KEY"), "Content-Type": "application/json",
           "Prefer": "resolution=merge-duplicates,return=minimal"})
    return len(rows)
