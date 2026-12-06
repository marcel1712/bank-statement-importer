import io

import pytest

from parser import storage

KEY = "uploads/" + "a" * 64 + ".pdf"


class FakeS3:
    # answers get_object like boto3 does, with the body as a stream
    def __init__(self, objects=None):
        self.objects = objects or {}
        self.calls = []

    def get_object(self, Bucket, Key):
        self.calls.append((Bucket, Key))
        if (Bucket, Key) not in self.objects:
            raise LookupError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}


def test_fetch_reads_the_object_from_the_bucket():
    s3 = FakeS3({("statements", KEY): b"%PDF-1.4"})
    assert storage.PdfStore(s3, "statements").fetch(KEY) == b"%PDF-1.4"
    assert s3.calls == [("statements", KEY)]


def test_missing_object_raises():
    with pytest.raises(LookupError):
        storage.PdfStore(FakeS3(), "statements").fetch(KEY)


@pytest.mark.parametrize("key", [
    "",
    None,
    "../../etc/passwd",
    "uploads/../segredo.pdf",
    "/data/uploads/" + "a" * 64 + ".pdf",
    "uploads/" + "A" * 64 + ".pdf",
    "uploads/" + "a" * 63 + ".pdf",
    "uploads/" + "a" * 65 + ".pdf",
    "uploads/" + "a" * 64 + ".txt",
    "uploads/" + "a" * 64 + ".pdf/",
    "exports/" + "a" * 64 + ".pdf",
])
def test_invalid_key_never_reaches_the_bucket(key):
    s3 = FakeS3()
    with pytest.raises(ValueError):
        storage.PdfStore(s3, "statements").fetch(key)
    assert s3.calls == []


def test_store_needs_a_bucket():
    with pytest.raises(ValueError):
        storage.PdfStore(FakeS3(), "")


def test_from_env_points_to_the_emulator_when_there_is_an_endpoint():
    store = storage.from_env({"S3_BUCKET": "statements", "S3_ENDPOINT_URL": "http://storage:8333"})
    assert store.bucket == "statements"
    assert store.client.meta.endpoint_url == "http://storage:8333"


def test_from_env_without_bucket_fails_on_start():
    with pytest.raises(ValueError):
        storage.from_env({"S3_ENDPOINT_URL": "http://storage:8333"})
