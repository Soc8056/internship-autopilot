"""Dry-run network guard — keeps a dry run from transmitting anything.

A dry run must not send the candidate's data anywhere, but some ATSs persist
form state BEFORE submit: Ashby autosaves each answer (`ApiSetFormValue`) and
uploads the résumé the moment it is attached (`ApiCreateFileUploadHandle`).
Skipping the submit click is therefore not enough. This guard aborts, inside
the browser, every request that could carry the candidate's data:

  - PUT / PATCH / DELETE
  - multipart or binary bodies (file uploads)
  - GraphQL write operations (op name starts Set/Create/Submit/Upload/Update/
    Apply/Save/Delete)
  - URLs for uploads / object storage / submit endpoints
  - ANY request whose body contains the candidate's email, phone or name

Read-only requests (page loads, GraphQL queries) pass, so the form renders.
"""

from __future__ import annotations

import re

_WRITE_OP = re.compile(r"[?&](?:op|operationName)=(?:Api)?(Set|Create|Submit|Upload|Update|Apply|Save|Delete)", re.I)
_WRITE_OP_BODY = re.compile(r'"operationName"\s*:\s*"(?:Api)?(Set|Create|Submit|Upload|Update|Apply|Save|Delete)', re.I)
_RISKY_URL = re.compile(r"upload|presign|s3[.-][a-z0-9-]*\.?amazonaws|amazonaws\.com|storage\.googleapis|/submit|/apply\b|attachment", re.I)


def candidate_secrets(profile: dict) -> list[str]:
    """Lower-cased strings that must never leave the browser in a dry run."""
    ident = (profile or {}).get("identity", {}) or {}
    out = []
    for key in ("email", "full_name"):
        v = str(ident.get(key) or "").strip().lower()
        if len(v) >= 5:
            out.append(v)
    digits = re.sub(r"\D", "", str(ident.get("phone") or ""))
    if len(digits) >= 7:
        out += [digits[-7:], f"{digits[-7:-4]}-{digits[-4:]}"]
    return out


def block_reason(method: str, url: str, content_type: str, body: str | None, secrets: list[str]) -> str | None:
    """Why this request must be aborted in a dry run, or None to let it through."""
    method = (method or "GET").upper()
    if method in ("PUT", "PATCH", "DELETE"):
        return method
    if method != "POST":
        return None
    if body is None or "multipart" in (content_type or "").lower():
        return "file upload / binary body"
    if _WRITE_OP.search(url) or _WRITE_OP_BODY.search(body[:2000]):
        return "write operation"
    if _RISKY_URL.search(url):
        return "upload/submit endpoint"
    low = body.lower()
    if any(s in low for s in secrets):
        return "body carries candidate data"
    return None


def install(context, profile: dict, blocked: list | None = None) -> list:
    """Route every request of a Playwright BrowserContext through the guard.
    Returns the list that collects blocked requests (for logging)."""
    blocked = [] if blocked is None else blocked
    secrets = candidate_secrets(profile)

    def _route(route, request):
        try:
            body = request.post_data
        except Exception:      # binary payloads can't be decoded as text
            body = None
        if request.method.upper() == "POST" and body is None:
            try:
                body = None if request.post_data_buffer else ""
            except Exception:
                body = None
        reason = block_reason(request.method, request.url,
                              request.headers.get("content-type", ""), body, secrets)
        if reason:
            blocked.append({"reason": reason, "method": request.method, "url": request.url[:200]})
            return route.abort()
        return route.continue_()

    context.route("**/*", _route)
    return blocked
