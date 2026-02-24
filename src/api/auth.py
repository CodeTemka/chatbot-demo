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


def _read_env_csv(var_name: str) -> Tuple[str, ...]:
    raw = os.getenv(var_name, "")
    values = [item.strip() for item in raw.split(",") if item.strip()]
    return tuple(values)


def _decode_entra_token(token: str) -> Dict:
    tenant_id = os.getenv("AZURE_TENANT_ID", "").strip()
    audience = os.getenv("AZURE_CLIENT_ID", "").strip()

    if not tenant_id or not audience:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Entra auth is enabled but AZURE_TENANT_ID / AZURE_CLIENT_ID are missing.",
        )

    configured_issuers = _read_env_csv("AZURE_ISSUERS")
    if configured_issuers:
        valid_issuers = configured_issuers
    else:
        issuer = os.getenv("AZURE_ISSUER", "").strip()
        if issuer:
            valid_issuers = (issuer,)
        else:
            # Accept common Entra issuer forms (v2 and legacy v1).
            valid_issuers = (
                f"https://login.microsoftonline.com/{tenant_id}/v2.0",
                f"https://login.microsoftonline.com/{tenant_id}",
                f"https://sts.windows.net/{tenant_id}/",
            )

    configured_audiences = _read_env_csv("AZURE_AUDIENCES")
    valid_audiences = configured_audiences or (audience, f"api://{audience}")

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
            audience=list(valid_audiences),
            options={"require": ["exp", "iat", "iss", "aud"], "verify_iss": False},
        )
        normalized_issuer = str(claims.get("iss", "")).strip().rstrip("/")
        normalized_allowed_issuers = {
            value.strip().rstrip("/")
            for value in valid_issuers
            if value and value.strip()
        }
        if normalized_issuer not in normalized_allowed_issuers:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid token issuer: {claims.get('iss')}",
            )

        token_tid = str(claims.get("tid", "")).strip()
        if token_tid and token_tid != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid token tenant: {token_tid}",
            )
        return claims
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid bearer token: {exc}")


def get_current_user_context(request: Request) -> Dict[str, str]:
    auth_required = os.getenv("AUTH_REQUIRED", "false").lower() == "true"
    auth_mode = os.getenv("AUTH_MODE", "dev").lower().strip()
    tenant_id = os.getenv("AZURE_TENANT_ID", "").strip()
    audience = os.getenv("AZURE_CLIENT_ID", "").strip()
    entra_configured = bool(tenant_id and audience)
    entra_enabled = auth_required or auth_mode == "entra"

    auth_header = request.headers.get("Authorization", "")

    bearer_token = _parse_bearer_token(auth_header)
    if bearer_token:
        if entra_enabled or entra_configured:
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
