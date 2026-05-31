import logging
import json
import boto3

logger = logging.getLogger(__name__)


class AWSService:
    def get_secret(self, secret_name: str, region: str = "us-east-2") -> dict:
        """
        Fetch a secret from AWS Secrets Manager.

        :param secret_name: full secret path e.g. /opto/dev/t2/HUBSPOT_API_KEY
        :param region: AWS region
        :return: dict of secret key/value pairs
        """
        try:
            client = boto3.client("secretsmanager", region_name=region)
            response = client.get_secret_value(SecretId=secret_name)
            secret = response.get("SecretString")
            return json.loads(secret)
        except Exception as e:
            logger.error("Failed to get secret %s from AWS: %s", secret_name, e)
            raise


aws_service = AWSService()