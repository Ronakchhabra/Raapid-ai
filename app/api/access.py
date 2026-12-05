"""Role-based access and the question limit. With no access codes configured everyone is an admin (local use).

Roles are held by shared codes: ACCESS_CODE (viewer), EDITOR_CODE (editor), ADMIN_CODE (admin). Once any code
is set, every API call except health needs one, as the `access_code` cookie or `x-access-code` header.
This is not per-person identity: a real deployment would take roles from single sign-on.

RATE_LIMIT_PER_HOUR: a ceiling on questions, because each one spends model quota. Counted per process, which
is the whole service while it runs as a single instance.
"""

from __future__ import annotations

import secrets
import time
from collections import deque
from collections.abc import Awaitable, Callable
from enum import StrEnum
from urllib.parse import unquote

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.config import Settings

OPEN_PATHS = {"/api/health"}
QUESTION_PATHS = ("/api/query", "/api/chat")
HOUR_S = 3600.0


class Role(StrEnum):
    VIEWER = "viewer"
    EDITOR = "editor"
    ADMIN = "admin"


class Permission(StrEnum):
    ASK = "ask"
    UPLOAD = "upload"
    DELETE = "delete"


ROLE_PERMISSIONS: dict[Role, tuple[Permission, ...]] = {
    Role.VIEWER: (Permission.ASK,),
    Role.EDITOR: (Permission.ASK, Permission.UPLOAD),
    Role.ADMIN: (Permission.ASK, Permission.UPLOAD, Permission.DELETE),
}


def permissions(role: Role, settings: Settings) -> list[Permission]:
    """What the role may do here. A read-only deployment removes document changes from everyone."""
    return [p for p in ROLE_PERMISSIONS[role] if p is Permission.ASK or not settings.read_only]


class AccessGuard:
    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        configured = {
            Role.ADMIN: settings.admin_code,
            Role.EDITOR: settings.editor_code,
            Role.VIEWER: settings.access_code,
        }
        self.codes = {role: c.get_secret_value() for role, c in configured.items() if c.get_secret_value()}
        self.limit = settings.rate_limit_per_hour
        self.clock = clock
        self._asked: deque[float] = deque()

    def role_of(self, request: Request) -> Role | None:
        if not self.codes:
            return Role.ADMIN
        offered = (request.headers.get("x-access-code") or unquote(request.cookies.get("access_code", ""))).encode()
        # Highest role first. Constant-time comparison, so timing reveals nothing about a code.
        return next((r for r, code in self.codes.items() if secrets.compare_digest(offered, code.encode())), None)

    def _wait_s(self) -> int:
        """0 if a question may be asked now (and counts it), else the seconds until one may."""
        now = self.clock()
        while self._asked and now - self._asked[0] >= HOUR_S:
            self._asked.popleft()
        if len(self._asked) >= self.limit:
            return int(HOUR_S - (now - self._asked[0])) + 1
        self._asked.append(now)
        return 0

    async def __call__(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        path = request.url.path
        role = self.role_of(request)
        if path.startswith("/api/") and path not in OPEN_PATHS and role is None:
            return JSONResponse({"detail": "An access code is required."}, status_code=401)
        if path.startswith("/mcp") and role is not Role.ADMIN:  # direct tool access skips the agent's checks
            return JSONResponse({"detail": "The MCP endpoint needs the admin code."}, status_code=403)
        request.state.role = role
        asks = request.method == "POST" and path.startswith(QUESTION_PATHS)
        if self.limit > 0 and asks and (wait := self._wait_s()):
            detail = "The hourly question limit of this demo is used up. Try again later."
            return JSONResponse({"detail": detail}, status_code=429, headers={"Retry-After": str(wait)})
        return await call_next(request)
