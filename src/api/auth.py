import base64
import os
from functools import lru_cache
from typing import Dict, Optional, Tuple

import jwt
from fastapi import HTTPException, Request, status


def _parse_basic_auth(header_value: str) -> Tuple[Optional[str], Optional[str]]:
    if not header_value.lower().startswith("basic "):
        return None, None
    token = header_value.split(" ", 1)[1].strip()
    try:
        decoded = base64.b64decode(token).decode("utf-8")
        username, password = decoded.split(":", 1)
        return username.strip(), password
    except Exception:
        return None, None


def _parse_bearer_token(header_value: str) -> Optional[str]:
    if not header_value.lower().startswith("bearer "):
        return None
    return header_value.split(" ", 1)[1].strip()


@lru_cache(maxsize=8)
def _jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(jwks_url)


def _decode_entra_token(token: str) -> Dict:
    tenant_id = os.getenv("AZURE_TENANT_ID", "").strip()
    audience = os.getenv("AZURE_CLIENT_ID", "").strip()

    if not tenant_id or not audience:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Entra auth is enabled but AZURE_TENANT_ID / AZURE_CLIENT_ID are missing.",
        )

    issuer = os.getenv("AZURE_ISSUER", f"https://login.microsoftonline.com/{tenant_id}/v2.0").strip()
    jwks_url = os.getenv(
        "AZURE_JWKS_URL",
        f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys",
    ).strip()

    try:
        signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=audience,
            issuer=issuer,
            options={"require": ["exp", "iat", "iss", "aud"]},
        )
        return claims
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid bearer token: {exc}")


def get_current_user_context(request: Request) -> Dict[str, str]:
    auth_required = os.getenv("AUTH_REQUIRED", "false").lower() == "true"
    auth_mode = os.getenv("AUTH_MODE", "dev").lower().strip()

    auth_header = request.headers.get("Authorization", "")

    bearer_token = _parse_bearer_token(auth_header)
    if bearer_token:
        claims = _decode_entra_token(bearer_token)
        user_id = str(claims.get("oid") or claims.get("sub") or claims.get("preferred_username") or "")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing stable user claim")
        return {"user_id": user_id, "auth_type": "bearer"}

    username, password = _parse_basic_auth(auth_header)
    if username:
        expected_password = os.getenv("BASIC_AUTH_PASSWORD", "dev-password")
        if password != expected_password:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
        return {"user_id": username, "auth_type": "basic"}

    header_user = request.headers.get("X-User-Id", "").strip()
    if header_user:
        return {"user_id": header_user, "auth_type": "header"}

    if auth_required or auth_mode == "entra":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    return {"user_id": "anonymous", "auth_type": "anonymous"}


def get_current_user_id(request: Request) -> str:
    return get_current_user_context(request)["user_id"]
