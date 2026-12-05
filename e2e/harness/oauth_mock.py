"""Local mock HTTP server for Google OAuth2 token exchange, userinfo, and Colab /tun/m/ccu-info."""

from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse


@dataclass
class OAuthAccountProfile:
    email: str
    access_token: str
    refresh_token: str
    balance_cu: float = 100.0
    usage_rate_per_hour: float = 0.0
    active_assignments: int = 0
    eligible_gpus: List[str] = field(default_factory=lambda: ["T4", "L4", "A100"])


class OAuthMockServer:
    """In-process threaded HTTP server simulating Google OAuth2 + Colab CCU endpoints."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self.port = port or _pick_free_port()
        self.codes: Dict[str, str] = {}  # auth_code -> access_token
        self.accounts_by_token: Dict[str, OAuthAccountProfile] = {}
        self.accounts_by_refresh: Dict[str, OAuthAccountProfile] = {}
        self.requests_log: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def token_url(self) -> str:
        return f"{self.base_url}/token"

    @property
    def userinfo_url(self) -> str:
        return f"{self.base_url}/v1/userinfo"

    @property
    def ccu_info_url(self) -> str:
        return f"{self.base_url}/tun/m/ccu-info"

    def register_account(
        self,
        email: str,
        access_token: str,
        refresh_token: str,
        auth_code: Optional[str] = None,
        balance_cu: float = 100.0,
        usage_rate_per_hour: float = 0.0,
        active_assignments: int = 0,
    ) -> OAuthAccountProfile:
        profile = OAuthAccountProfile(
            email=email,
            access_token=access_token,
            refresh_token=refresh_token,
            balance_cu=balance_cu,
            usage_rate_per_hour=usage_rate_per_hour,
            active_assignments=active_assignments,
        )
        with self._lock:
            self.accounts_by_token[access_token] = profile
            self.accounts_by_refresh[refresh_token] = profile
            if auth_code:
                self.codes[auth_code] = access_token
        return profile

    def set_balance(
        self,
        email: str,
        balance_cu: float,
        usage_rate_per_hour: Optional[float] = None,
        active_assignments: Optional[int] = None,
    ) -> None:
        with self._lock:
            for prof in self.accounts_by_token.values():
                if prof.email == email:
                    prof.balance_cu = balance_cu
                    if usage_rate_per_hour is not None:
                        prof.usage_rate_per_hour = usage_rate_per_hour
                    if active_assignments is not None:
                        prof.active_assignments = active_assignments

    def start(self) -> "OAuthMockServer":
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8", errors="replace")
                with parent._lock:
                    parent.requests_log.append(
                        {
                            "ts": time.time(),
                            "method": "POST",
                            "path": parsed.path,
                            "headers": dict(self.headers),
                            "body": raw_body,
                        }
                    )

                if parsed.path in ("/token", "/oauth2/v4/token"):
                    if self.headers.get("Content-Type", "").startswith("application/json"):
                        params = {k: [str(v)] for k, v in json.loads(raw_body or "{}").items()}
                    else:
                        params = parse_qs(raw_body)
                    grant = (params.get("grant_type") or [""])[0]
                    with parent._lock:
                        profile: Optional[OAuthAccountProfile] = None
                        if grant == "refresh_token":
                            rt = (params.get("refresh_token") or [""])[0]
                            profile = parent.accounts_by_refresh.get(rt)
                        else:
                            code = (params.get("code") or [""])[0]
                            tok = parent.codes.get(code)
                            if tok:
                                profile = parent.accounts_by_token.get(tok)
                    if not profile:
                        self._send_json(400, {"error": "invalid_grant", "error_description": "Invalid code or refresh token"})
                        return
                    self._send_json(
                        200,
                        {
                            "access_token": profile.access_token,
                            "refresh_token": profile.refresh_token,
                            "expires_in": 3600,
                            "token_type": "Bearer",
                            "scope": "openid email https://www.googleapis.com/auth/colaboratory",
                        },
                    )
                    return

                self._send_json(404, {"error": "not_found"})

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                auth = self.headers.get("Authorization", "")
                token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                with parent._lock:
                    parent.requests_log.append(
                        {
                            "ts": time.time(),
                            "method": "GET",
                            "path": parsed.path,
                            "has_auth": bool(token),
                        }
                    )
                    profile = parent.accounts_by_token.get(token)

                if parsed.path in ("/v1/userinfo", "/userinfo", "/oauth2/v2/userinfo", "/oauth2/v3/userinfo"):
                    if not profile:
                        self._send_json(401, {"error": "invalid_token"})
                        return
                    self._send_json(
                        200,
                        {
                            "sub": f"uid-{profile.email}",
                            "id": f"uid-{profile.email}",
                            "email": profile.email,
                            "email_verified": True,
                            "verified_email": True,
                        },
                    )
                    return

                if parsed.path == "/tun/m/ccu-info":
                    if not profile:
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    # Strip Colab's optional XSSI prefix if caller expects JSON or standard ccu-info payload
                    self._send_json(
                        200,
                        {
                            "currentBalance": profile.balance_cu,
                            "consumptionRateHourly": profile.usage_rate_per_hour,
                            "assignmentsCount": profile.active_assignments,
                            "eligibleGpus": profile.eligible_gpus,
                        },
                    )
                    return

                if parsed.path == "/health":
                    self._send_json(200, {"status": "ok"})
                    return

                self._send_json(404, {"error": "not_found"})

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
