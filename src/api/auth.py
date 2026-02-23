import base64
import os

from fastapi import HTTPException, Request, status


def _parse_basic_auth(header_value: str):
    if not header_value.lower().startswith("basic "):
        return None, None
    token = header_value.split(" ", 1)[1].strip()
    try:
        decoded = base64.b64decode(token).decode("utf-8")
        username, password = decoded.split(":", 1)
        return username.strip(), password
    except Exception:
        return None, None


def get_current_user_id(request: Request) -> str:
    auth_required = os.getenv("AUTH_REQUIRED", "false").lower() == "true"

    auth_header = request.headers.get("Authorization", "")
    username, password = _parse_basic_auth(auth_header)

    if username:
        expected_password = os.getenv("BASIC_AUTH_PASSWORD", "dev-password")
        if password != expected_password:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
        return username

    header_user = request.headers.get("X-User-Id", "").strip()
    if header_user:
        return header_user

    if auth_required:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    return "anonymous"
