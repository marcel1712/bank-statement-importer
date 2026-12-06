"""Where the worker gets the pdfs. The C# service writes them to S3, the parser only reads.

In AWS the credentials come from the role of the container, nothing in the config.
Locally the same code talks to an S3 emulator, set by S3_ENDPOINT_URL.
"""
import os
import re

KEY_PATTERN = re.compile(r"^uploads/[0-9a-f]{64}\.pdf$")


def is_valid_key(key) -> bool:
    # only the keys the C# side builds, nothing else from a message reaches the bucket
    return isinstance(key, str) and KEY_PATTERN.match(key) is not None


class PdfStore:
    def __init__(self, client, bucket: str):
        if not bucket:
            raise ValueError("bucket is required")
        self.client = client
        self.bucket = bucket

    def fetch(self, key: str) -> bytes:
        if not is_valid_key(key):
            raise ValueError("invalid storage key")
        # a missing object raises, the worker sends the message to the dead letter queue
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        with response["Body"] as body:
            return body.read()


def from_env(environ=None) -> PdfStore:
    import boto3
    from botocore.config import Config

    environ = os.environ if environ is None else environ
    endpoint = environ.get("S3_ENDPOINT_URL") or None
    # the emulator wants the bucket in the path, real S3 works either way
    config = Config(s3={"addressing_style": "path"}) if endpoint else None
    client = boto3.client("s3", endpoint_url=endpoint, config=config)
    return PdfStore(client, environ.get("S3_BUCKET", ""))
