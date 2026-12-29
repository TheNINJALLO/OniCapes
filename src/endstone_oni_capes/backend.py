"""Autostart private HTTP service. Publish through an HTTPS reverse proxy.
Staff logins use HttpOnly sessions and CSRF tokens; game identity uses private
one-use submission codes. No HTTP thread touches an Endstone object.
"""
from __future__ import annotations

from collections import OrderedDict
from http.cookies import SimpleCookie
from .auth import StaffAuth, TTL
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import ipaddress
import json
from pathlib import Path
import secrets
from threading import BoundedSemaphore, Lock, Thread
import time
from urllib.parse import urlsplit

from .management import CatalogueManager, Conflict
from .storage import atomic_json, read_json

DEFAULT_BACKEND = {"config_version": 3, "enabled": True, "host": "127.0.0.1", "port": 8100,
                   "public_origin": "", "reverse_proxy_confirmed": False,
                   "public_catalogue": True, "player_submissions": True}
STATIC = {"/": ("web", "index.html", "text/html; charset=utf-8"),
          "/admin": ("web", "index.html", "text/html; charset=utf-8"),
          "/app.js": ("web", "app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("web", "style.css", "text/css; charset=utf-8"),
          "/creator": ("web", "creator.html", "text/html; charset=utf-8"),
          "/advanced": ("web", "advanced.html", "text/html; charset=utf-8"),
          "/creator.css": ("web", "creator.css", "text/css; charset=utf-8"),
          "/scene.js": ("web", "scene.js", "text/javascript; charset=utf-8"),
          "/icons.js": ("web", "icons.js", "text/javascript; charset=utf-8"),
          "/advanced.js": ("web", "advanced.js", "text/javascript; charset=utf-8"),
          "/creator.js": ("web", "creator.js", "text/javascript; charset=utf-8"),
          "/template.png": ("templates", "TK_Cape_Blank_64x32.png", "image/png"),
          "/uv-guide.svg": ("templates", "TK_Cape_UV_Guide.svg", "image/svg+xml"),
          "/creator-guide.txt": ("templates", "CREATOR_README.txt", "text/plain; charset=utf-8")}


def install_backend_files(root: Path):
    root = Path(root)
    if not (root / "backend.json").exists():
        atomic_json(root / "backend.json", DEFAULT_BACKEND)
    else:
        prior = read_json(root / "backend.json", 16384)
        if isinstance(prior, dict) and "config_version" not in prior:
            backup = root / "backend.pre-0.5.0.json"
            if not backup.exists():
                backup.write_bytes((root / "backend.json").read_bytes())
            prior = prior | {"enabled": True, "config_version": 2}
            atomic_json(root / "backend.json", prior)
        # One-time 0.5.1 port migration. Keep explicitly configured other ports,
        # the enabled flag and all deployment/access settings. Do not change the
        # public HTTPS origin: its external port is independent of this listener.
        if isinstance(prior, dict) and prior.get("config_version") == 2:
            backup = root / "backend.pre-0.5.1.json"
            try:
                with backup.open("xb") as stream:
                    stream.write((root / "backend.json").read_bytes())
            except FileExistsError:
                pass
            migrated = prior | {"config_version": 3}
            if prior.get("port", 8096) == 8096:
                migrated["port"] = 8100
            atomic_json(root / "backend.json", migrated)
    token_path = root / "backend-token.txt"
    if not token_path.exists():
        with token_path.open("x", encoding="ascii") as stream:
            stream.write(secrets.token_urlsafe(48) + "\n")
        try:
            token_path.chmod(0o600)
        except OSError:
            pass
    templates = root / "creator_templates"
    templates.mkdir(exist_ok=True)
    assets = files("endstone_oni_capes")
    for name in ("TK_Cape_Blank_64x32.png", "TK_Cape_UV_Guide.svg", "CREATOR_README.txt"):
        target = templates / name
        if not target.exists():
            target.write_bytes(assets.joinpath("templates", name).read_bytes())


def load_backend_config(root):
    data = read_json(Path(root) / "backend.json", 16384)
    if not isinstance(data, dict) or set(data) - set(DEFAULT_BACKEND):
        raise ValueError("backend.json contains unknown settings")
    result = DEFAULT_BACKEND | data
    if result["config_version"] != 3:
        raise ValueError("backend config_version must be 3")
    for key in ("enabled", "reverse_proxy_confirmed", "public_catalogue", "player_submissions"):
        if type(result[key]) is not bool:
            raise ValueError(key + " must be true or false")
    if type(result["port"]) is not int or not 1024 <= result["port"] <= 65535:
        raise ValueError("backend port must be 1024-65535")
    if result["host"] not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError("backend host must be 127.0.0.1 or 0.0.0.0")
    origin = result["public_origin"]
    if not isinstance(origin, str) or len(origin) > 200:
        raise ValueError("invalid public_origin")
    if origin:
        parts = urlsplit(origin)
        if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password or
                parts.path or parts.query or parts.fragment or not parts.netloc.isascii()):
            raise ValueError("public_origin must be an HTTPS origin without a path or trailing slash")
        try:
            parts.port
        except ValueError as exc:
            raise ValueError("invalid public_origin port") from exc
    if result["host"] == "0.0.0.0" and (not origin or not result["reverse_proxy_confirmed"]):
        raise ValueError("non-loopback binding requires public_origin and reverse_proxy_confirmed=true; firewall the raw port")
    return result


class RateLimiter:
    def __init__(self, limit=180):
        self.limit = limit
        self.lock = Lock()
        self.windows = OrderedDict()

    def allow(self, ip):
        now = time.monotonic()
        with self.lock:
            start, count = self.windows.get(ip, (now, 0))
            if now - start >= 60:
                start, count = now, 0
            self.windows[ip] = (start, count + 1)
            self.windows.move_to_end(ip)
            while len(self.windows) > 256:
                self.windows.popitem(last=False)
            return count < self.limit


class LimitedServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = True
    request_queue_size = 16

    def __init__(self, addr, handler):
        self._slots = BoundedSemaphore(8)
        super().__init__(addr, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request, client_address):
        # Do not leak request data, auth values or player IDs to logs.
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "TKCapes/0.6.3"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *args):
        pass

    def _reply(self, status, body, content_type="application/json; charset=utf-8", extra_headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=True).encode()
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            self.wfile.write(body)
        except (OSError, TimeoutError):
            pass

    def _guard(self):
        if not self.server.limiter.allow(self.client_address[0]):
            self._reply(429, {"error": "request limit reached; retry later"})
            return False
        config = self.server.config
        hostname = self.headers.get("Host", "").lower()
        port = self.server.server_address[1]
        valid = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = config["public_origin"]
        if origin:
            valid.add(urlsplit(origin).netloc.lower())
        if hostname not in valid or len(self.headers.get_all("Host", [])) != 1:
            self._reply(403, {"error": "unrecognized host"})
            return False
        origin_header = self.headers.get("Origin")
        same_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        if origin:
            same_origins.add(origin)
        if origin_header is not None and origin_header not in same_origins:
            self._reply(403, {"error": "cross-origin requests are not permitted"})
            return False
        if self.headers.get("Sec-Fetch-Site", "") == "cross-site":
            self._reply(403, {"error": "cross-site requests are not permitted"})
            return False
        return True

    def _cookie(self):
        try:
            raw = self.headers.get("Cookie", "")
            if len(raw) > 4096:
                return ""
            cookie = SimpleCookie(raw)
            return cookie["tk_capes_staff"].value if "tk_capes_staff" in cookie else ""
        except Exception:
            return ""

    def _session_cookie(self, value, clear=False):
        secure = "; Secure" if self.server.config["public_origin"] else ""
        return f"tk_capes_staff={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={0 if clear else TTL}" + secure

    def _staff(self, *, changing=False, allow_initial=False):
        s = self.server.auth.session(self._cookie())
        if not s:
            self._reply(401, {"error": "Staff sign-in required"})
            return None
        if changing and not secrets.compare_digest(self.headers.get("X-CSRF-Token", ""), s["csrf"]):
            self._reply(403, {"error": "Invalid session request token; sign in again"})
            return None
        if s["must_change"] and not allow_initial:
            self._reply(403, {"error": "Change your temporary password before administering capes", "must_change": True})
            return None
        self.admin_user = "staff:" + s["username"]
        self.admin_role = s["role"]
        return s

    def _admin(self):
        # Legacy bearer remains available for trusted server automation. The web
        # UI never receives or stores this secret; staff use cookie sessions.
        header = self.headers.get("Authorization", "")
        expected = "Bearer " + self.server.token
        if header:
            if len(header) <= 200 and secrets.compare_digest(header.encode(), expected.encode()):
                self.admin_user, self.admin_role = "backend-api", "owner"
                return True
            self._reply(401, {"error": "Invalid admin API token"})
            return False
        return bool(self._staff(changing=self.command == "POST"))

    def do_GET(self):
        if not self._guard():
            return
        if "?" in self.path or "#" in self.path:
            self._reply(400, {"error": "query strings are not accepted; never put tokens in URLs"})
            return
        if self.path in STATIC:
            directory, name, content_type = STATIC[self.path]
            body = files("endstone_oni_capes").joinpath(directory, name).read_bytes()
            self._reply(200, body, content_type)
        elif self.path == "/api/public":
            if not self.server.config["public_catalogue"]:
                self._reply(403, {"error": "public catalogue is disabled"})
            else:
                self._reply(200, self.server.manager.snapshot())
        elif self.path == "/api/auth/session":
            s = self._staff(allow_initial=True)
            if s:
                self._reply(200, s)
        elif self.path == "/api/auth/users":
            s = self._staff()
            if s:
                if s["role"] != "owner":
                    self._reply(403, {"error": "Owner account required"})
                else:
                    self._reply(200, self.server.auth.users())
        elif self.path == "/api/admin/updates":
            if self._admin():
                with self.server.manager.lock:
                    pending = sum(s["status"] == "pending" for s in self.server.manager.state["submissions"].values())
                    revision = self.server.manager.version()
                self._reply(200, {"revision": revision, "pending": pending,
                    "publication": self.server.publisher.snapshot() if self.server.publisher else {"state": "pack_free", "requires_resource_pack": False}})
        elif self.path == "/api/admin/state":
            if self._admin():
                state = self.server.manager.snapshot(admin=True)
                state.pop("notifications", None)
                state["publication"] = self.server.publisher.snapshot() if self.server.publisher else {"state": "pack_free", "requires_resource_pack": False}
                self._reply(200, state)
        else:
            self._reply(404, {"error": "not found"})

    def _json(self):
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or self.headers.get("Transfer-Encoding"):
            raise ValueError("one Content-Length is required; chunked uploads are not accepted")
        length = int(lengths[0])
        if not 2 <= length <= 400000:
            raise ValueError("request must be between 2 and 400000 bytes")
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type must be application/json")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError("incomplete request")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("JSON object required")
        return data

    def do_POST(self):
        if not self._guard():
            return
        auth_paths = {"/api/auth/login", "/api/auth/logout", "/api/auth/password", "/api/auth/users"}
        player_paths = {"/api/submit", "/api/creator/link", "/api/creator/submit"}
        if self.path not in auth_paths | player_paths | {"/api/admin/action", "/api/admin/publish"}:
            self._reply(404, {"error": "not found"})
            return
        if self.path.startswith("/api/admin/") and not self._admin():
            return
        if self.path in player_paths and not self.server.config["player_submissions"]:
            self._reply(403, {"error": "player submissions are disabled"})
            return
        if self.path in player_paths:
            # Separate from ordinary web navigation/auth. Do not trust client-
            # supplied forwarding headers to evade the short-code guess limit.
            if (not self.server.submit_limiter.allow(self.client_address[0]) or
                    not self.server.submit_global_limiter.allow("all")):
                self._reply(429, {"error": "Too many submission attempts. Wait one minute and retry."},
                            extra_headers={"Retry-After": "60"})
                return
        try:
            data = self._json()
            if self.path in auth_paths:
                if self.path == "/api/auth/login":
                    if set(data) != {"username", "password"}:
                        raise ValueError("Username and password required")
                    token, session = self.server.auth.login(data["username"], data["password"], self.client_address[0])
                    self._reply(200, session, extra_headers={"Set-Cookie": self._session_cookie(token)})
                    return
                session = self._staff(changing=True, allow_initial=self.path in {"/api/auth/logout", "/api/auth/password"})
                if not session:
                    return
                if self.path == "/api/auth/logout":
                    self.server.auth.logout(self._cookie())
                    self._reply(200, {"ok": True}, extra_headers={"Set-Cookie": self._session_cookie("", clear=True)})
                elif self.path == "/api/auth/password":
                    self.server.auth.change_password(session["username"], data.get("old_password"), data.get("new_password"))
                    self._reply(200, {"ok": True}, extra_headers={"Set-Cookie": self._session_cookie("", clear=True)})
                elif session["role"] != "owner":
                    self._reply(403, {"error": "Owner account required"})
                else:
                    op, name = data.get("op"), data.get("username")
                    if op == "create":
                        result = self.server.auth.create(name, data.get("role", "admin"))
                    elif op == "reset":
                        result = self.server.auth.reset(name)
                    elif op == "disable":
                        self.server.auth.disable(name, data.get("disabled")); result = {"ok": True}
                    else:
                        raise ValueError("Unknown staff account operation")
                    self._reply(200, result)
                return
            if self.path == "/api/admin/publish":
                # Compatibility endpoint: authenticated, but never publishes or
                # modifies the world. Cleanup requires the server console.
                result = {"publication": self.server.publisher.snapshot() if self.server.publisher else
                          {"state": "pack_free", "requires_resource_pack": False}, "queued": False}
            elif self.path == "/api/admin/action":
                if set(data) != {"op", "data", "revision"} or type(data["revision"]) is not int:
                    raise ValueError("op, data, and current revision are required")
                result = self.server.manager.act(data["op"], data["data"], expected=data["revision"], actor=self.admin_user)
                if self.server.publisher:
                    self.server.publisher.request()
            elif self.path == "/api/creator/submit":
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Creator ") or len(auth) > 120:
                    raise PermissionError("Link a creator code first.")
                if set(data) != {"metadata", "png_base64", "slot", "rights"} or data["rights"] is not True:
                    raise ValueError("A slot, design and permission confirmation are required.")
                png = self.server.manager._decode_upload(data["png_base64"])
                sid = self.server.manager.submit_linked(auth[8:], data["slot"], data["metadata"], png)
                result = {"submission": sid, "status": "pending"}
            else:
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Submission ") or len(auth) > 150:
                    raise PermissionError("a private /capes submit code is required")
                if self.path == "/api/creator/link":
                    if data:
                        raise ValueError("A code alone is required.")
                    result = self.server.manager.link_creator(auth[11:])
                    self._reply(200, {"ok": True, "result": result})
                    return
                if set(data) != {"metadata", "png_base64"}:
                    raise ValueError("metadata and png_base64 are required")
                png = self.server.manager._decode_upload(data["png_base64"])
                sid = self.server.manager.submit_player(auth[11:], data["metadata"], png)
                result = {"submission": sid, "status": "pending", "message": "Staff have received your design. Approval or rejection is delivered in game, including after your next login."}
            self._reply(200, {"ok": True, "result": result, "revision": self.server.manager.version()})
        except Conflict as exc:
            self._reply(409, {"error": str(exc)})
        except PermissionError as exc:
            self._reply(403, {"error": str(exc)})
        except (ValueError, TypeError, KeyError, UnicodeError) as exc:
            self._reply(400, {"error": str(exc)[:300]})
        except (OSError, TimeoutError):
            self._reply(503, {"error": "storage or request failed; no success was confirmed. Refresh to check state."})
        except Exception:
            self._reply(500, {"error": "unexpected backend error; refresh and inspect server logs"})

    def do_OPTIONS(self):
        self._reply(405, {"error": "cross-origin API access is disabled"})


class Backend:
    def __init__(self, root: Path, manager: CatalogueManager, config=None, *, auth=None, publisher=None):
        self.config = load_backend_config(root) if config is None else config
        path = Path(root) / "backend-token.txt"
        token = path.read_text(encoding="ascii").strip()
        if not 48 <= len(token) <= 128 or not all(c.isalnum() or c in "_-" for c in token):
            raise ValueError("invalid backend-token.txt; regenerate a strong URL-safe secret")
        auth = auth or StaffAuth(root)
        self.server = LimitedServer((self.config["host"], self.config["port"]), Handler)
        self.server.auth, self.server.publisher = auth, publisher
        self.server.config, self.server.manager = self.config, manager
        self.server.token, self.server.limiter = token, RateLimiter()
        self.server.submit_limiter = RateLimiter(limit=12)
        self.server.submit_global_limiter = RateLimiter(limit=120)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1},
                             name="TK-cape-backend", daemon=True)
        self.thread.start()

    @property
    def port(self):
        return self.server.server_address[1]

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
