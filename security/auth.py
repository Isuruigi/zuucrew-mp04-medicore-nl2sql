"""JWT authentication for the MediCore NL2SQL production system.

Implements token creation, validation, and demo user utilities using
the python-jose library with HS256 signing.
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

logger = logging.getLogger(__name__)


class UserContext(BaseModel):
    """Authenticated user context passed through the production pipeline.

    Attributes:
        user_id: Unique user identifier.
        username: Login username.
        role: Hospital role (matches ROLE_TABLE_PERMISSIONS keys).
        department: User's department name.
        full_name: Display name.
    """

    user_id: str
    username: str
    role: str  # 'admin' | 'doctor' | 'billing_staff' | 'nurse' | 'receptionist' | 'analyst'
    department: str
    full_name: str


class AuthException(Exception):
    """Authentication / authorisation failure.

    Attributes:
        message: Human-readable error message.
        http_status_code: Equivalent HTTP status (401, 403, etc.).
    """

    def __init__(self, message: str, http_status_code: int = 401) -> None:
        """Initialise with message and HTTP status.

        Args:
            message: Human-readable error description.
            http_status_code: HTTP status code to return to the client.
        """
        super().__init__(message)
        self.message = message
        self.http_status_code = http_status_code


def _get_jose() -> tuple:
    """Import python-jose components.

    Returns:
        Tuple of (jwt module, JWTError class).

    Raises:
        ImportError: If python-jose is not installed.
    """
    try:
        from jose import JWTError, jwt
        return jwt, JWTError
    except ImportError as exc:
        raise ImportError(
            "python-jose is required for JWT auth. Run: pip install python-jose[cryptography]"
        ) from exc


def create_access_token(user_context: UserContext) -> str:
    """Sign and return a JWT access token for a user.

    Args:
        user_context: The authenticated user's context.

    Returns:
        A JWT string signed with HS256.

    Raises:
        RuntimeError: If JWT_SECRET_KEY is not configured.
    """
    jwt_module, _ = _get_jose()
    secret = os.getenv("JWT_SECRET_KEY")
    algorithm = os.getenv("JWT_ALGORITHM", "HS256")
    expire_minutes = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))

    if not secret:
        raise RuntimeError("JWT_SECRET_KEY is not configured in .env")

    expire = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)
    payload = {
        "user_id": user_context.user_id,
        "username": user_context.username,
        "role": user_context.role,
        "department": user_context.department,
        "full_name": user_context.full_name,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt_module.encode(payload, secret, algorithm=algorithm)


def decode_token(token: str) -> UserContext:
    """Decode and validate a JWT token.

    Args:
        token: The JWT string to validate.

    Returns:
        The decoded UserContext.

    Raises:
        AuthException: If the token is expired, invalid, or missing fields.
    """
    jwt_module, JWTError = _get_jose()
    secret = os.getenv("JWT_SECRET_KEY")
    algorithm = os.getenv("JWT_ALGORITHM", "HS256")

    try:
        payload = jwt_module.decode(token, secret, algorithms=[algorithm])
        return UserContext(
            user_id=payload["user_id"],
            username=payload["username"],
            role=payload["role"],
            department=payload["department"],
            full_name=payload["full_name"],
        )
    except JWTError as exc:
        raise AuthException(
            message=f"Token validation failed: {exc}",
            http_status_code=401,
        ) from exc
    except KeyError as exc:
        raise AuthException(
            message=f"Token missing required field: {exc}",
            http_status_code=401,
        ) from exc


def get_demo_token(role: str = "analyst") -> str:
    """Create a JWT token for a demo/testing user.

    WARNING: For development and testing ONLY. Never use in production.

    Args:
        role: The role to assign (default: 'analyst').

    Returns:
        A signed JWT token string for the demo user.
    """
    demo_user = UserContext(
        user_id=f"demo-{role}-001",
        username=f"demo_{role}",
        role=role,
        department="MediCore IT",
        full_name=f"Demo {role.title()} User",
    )
    token = create_access_token(demo_user)
    logger.warning(
        "Demo token created for role='%s'. DO NOT use in production.", role
    )
    return token
