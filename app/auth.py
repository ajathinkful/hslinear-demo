import logging
import hmac
import hashlib

from fastapi import Security, HTTPException, status, Request
from fastapi.security import APIKeyHeader

from app.services.get_secret import get_secret

logger = logging.getLogger(__name__)


def validate_linear_signature(request: Request, body: bytes) -> bool:
    """
    Validates that the webhook request actually came from Linear
    by checking the signature Linear sends in the header.
    """
    auth_header = request.headers.get("Linear-Signature")
    webhook_secret = get_secret("LINEAR_WEBHOOK_SIGNING_SECRET")

    signature = hmac.new(
        webhook_secret.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    if signature != auth_header:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid linear signature",
        )