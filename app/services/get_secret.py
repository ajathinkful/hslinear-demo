import logging
import os

logger = logging.getLogger(__name__)


def get_secret(secret_name: str, region: str = "us-east-2") -> str:
    """
    Gets a secret from environment variables first.
    Falls back to AWS Secrets Manager if not found locally.

    :param secret_name:
    :param region:
    :return:
    """
    # try environment variables first
    value = os.getenv(secret_name)
    if value:
        return value

    # fall back to AWS Secrets Manager
    logger.warning("'%s' not found in env, trying AWS Secrets Manager...", secret_name)
    try:
        from app.services.aws import aws_service
        env = os.getenv("ENV", "dev")
        secret_full_name = f"/opto/{env}/t2/{secret_name}"
        secret = aws_service.get_secret(secret_full_name, region)
        return secret[secret_name]
    except Exception:
        logger.error("'%s' not found in env or AWS. quitting.", secret_name)
        raise