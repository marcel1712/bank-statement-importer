import hashlib
import json
import socket
import uuid
from types import SimpleNamespace

import pika
import pika.exceptions
import pytest

from parser import pipeline, worker
from parser.samples import generate


class FakeChannel:
    # records every call in order, so the tests can check that ack only comes after publish
    def __init__(self, publish_error=None):
        self.calls = []
        self.published = []
        self.publish_error = publish_error

    def basic_publish(self, exchange, routing_key, body, properties, mandatory=False):
        self.calls.append("publish")
        if self.publish_error:
            raise self.publish_error
        self.published.append(SimpleNamespace(routing_key=routing_key, body=body, properties=properties))

    def basic_ack(self, delivery_tag):
        self.calls.append(("ack", delivery_tag))

    def basic_nack(self, delivery_tag, requeue):
        self.calls.append(("nack", delivery_tag, requeue))


class MemoryStore:
    # stands in for S3, a missing key raises like a missing object does
    def __init__(self, files):
        self.files = files
        self.fetched = []

    def fetch(self, key):
        self.fetched.append(key)
        if key not in self.files:
            raise FileNotFoundError("object not found")
        return self.files[key]


def key_of(name):
    data = (generate.SAMPLES_DIR / name).read_bytes()
    return f"uploads/{hashlib.sha256(data).hexdigest()}.pdf"


def sample_store():
    return MemoryStore({key_of(p.name): p.read_bytes() for p in generate.SAMPLES_DIR.glob("*.pdf")})


MISSING_KEY = "uploads/" + "1" * 64 + ".pdf"


def message(name="itau_v1.pdf", **changes):
    body = {
        "importId": "4f1c2a9e-0000-4000-8000-000000000001",
        "storageKey": key_of(name),
        "sha256": "0" * 64,
        "correlationId": "9b7e6d5c-0000-4000-8000-000000000002",
    }
    body.update(changes)
    return json.dumps(body).encode("utf-8")


def deliver(body, channel=None, parse=None, store=None):
    channel = channel or FakeChannel()
    worker.on_message(channel, SimpleNamespace(delivery_tag=7), None, body, store or sample_store(), parse)
    return channel


def test_publishes_the_envelope_with_the_result_then_acks():
    channel = deliver(message())
    assert channel.calls == ["publish", ("ack", 7)]
    [sent] = channel.published
    assert sent.routing_key == worker.PARSED_QUEUE
    reply = json.loads(sent.body)
    assert list(reply) == ["importId", "storageKey", "sha256", "correlationId", "result"]
    assert reply["result"] == pipeline.parse(generate.SAMPLES_DIR / "itau_v1.pdf").result
    assert sent.properties.correlation_id == reply["correlationId"]
    assert sent.properties.delivery_mode == 2
    assert sent.properties.content_type == "application/json"


@pytest.mark.parametrize("name, code", [("scanned.pdf", "no_text_layer"), ("unknown_bank.pdf", "unknown_bank")])
def test_known_error_status_is_still_a_reply(name, code):
    channel = deliver(message(name))
    assert channel.calls == ["publish", ("ack", 7)]
    assert json.loads(channel.published[0].body)["result"]["status"] == code


def test_same_message_twice_gives_the_same_reply():
    # reprocessing is safe because the parser writes nothing and is deterministic
    first = deliver(message()).published[0].body
    second = deliver(message()).published[0].body
    assert first == second


def test_sha256_that_differs_is_published_as_is():
    channel = deliver(message(sha256="f" * 64))
    reply = json.loads(channel.published[0].body)
    assert reply["sha256"] == "f" * 64
    assert reply["result"]["file"]["sha256"] != reply["sha256"]
    assert channel.calls[-1] == ("ack", 7)


@pytest.mark.parametrize("body", [
    b"not json at all",
    b"\xff\xfe",
    b"[1, 2, 3]",
    json.dumps({"importId": "x", "sha256": "y", "correlationId": "z"}).encode(),
    json.dumps({"importId": "x", "storageKey": "", "sha256": "y", "correlationId": "z"}).encode(),
    message(storageKey="../../etc/passwd"),
    message(storageKey="/data/uploads/" + "a" * 64 + ".pdf"),
    message(storageKey="uploads/" + "A" * 64 + ".pdf"),
    message(storageKey="outra-pasta/" + "a" * 64 + ".pdf"),
])
def test_broken_message_goes_to_the_dead_letter_queue(body):
    store = sample_store()
    channel = deliver(body, store=store)
    assert channel.calls == [("nack", 7, False)]
    assert channel.published == []
    # an invalid key never reaches the bucket
    assert store.fetched == []


def test_missing_object_goes_to_the_dead_letter_queue(capsys):
    channel = deliver(message(storageKey=MISSING_KEY))
    assert channel.calls == [("nack", 7, False)]
    assert "error=FileNotFoundError" in capsys.readouterr().err


def test_pdf_is_read_from_the_key_in_the_message():
    store = sample_store()
    deliver(message("scanned.pdf"), store=store)
    assert store.fetched == [key_of("scanned.pdf")]


def test_bug_goes_to_the_dead_letter_queue_without_its_message(capsys):
    def broken(data):
        raise RuntimeError("PIX FULANO 1.234,56")

    channel = deliver(message(), parse=broken)
    assert channel.calls == [("nack", 7, False)]
    err = capsys.readouterr().err
    assert "error=RuntimeError" in err
    assert "FULANO" not in err


@pytest.mark.parametrize("error", [
    pika.exceptions.NackError([]),
    pika.exceptions.UnroutableError([]),
    pika.exceptions.AMQPConnectionError(),
])
def test_failed_publish_is_never_acked_and_goes_back_to_the_queue(error):
    channel = deliver(message(), FakeChannel(publish_error=error))
    assert channel.calls == ["publish", ("nack", 7, True)]


def test_correlation_id_on_every_log_line(capsys):
    deliver(message())
    deliver(message("scanned.pdf"))
    deliver(message(storageKey=MISSING_KEY))
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 3
    assert all("correlation_id=9b7e6d5c-0000-4000-8000-000000000002" in line for line in lines)
    assert all("import_id=4f1c2a9e-0000-4000-8000-000000000001" in line for line in lines)


def test_log_line_has_nothing_from_the_statement(capsys):
    deliver(message())
    err = capsys.readouterr().err
    statement = generate.itau_v1()
    for secret in (statement.agency, statement.account, statement.company, statement.company_cnpj):
        assert secret not in err


def test_ids_that_are_not_plain_tokens_stay_out_of_the_log():
    body = json.dumps({"correlationId": "PIX FULANO 1.234,56", "importId": "x" * 100}).encode()
    assert worker.ids_from(body) == {}


def test_declare_sets_up_the_dead_letter_queue():
    calls = []

    class Recorder:
        def __getattr__(self, name):
            return lambda **kwargs: calls.append((name, kwargs))

    worker.declare(Recorder())
    parse = next(kw for name, kw in calls if name == "queue_declare" and kw["queue"] == worker.PARSE_QUEUE)
    assert parse["durable"] is True
    assert parse["arguments"] == {
        "x-dead-letter-exchange": worker.DEAD_LETTER_EXCHANGE,
        "x-dead-letter-routing-key": worker.DEAD_LETTER_QUEUE,
    }
    queues = {kw["queue"] for name, kw in calls if name == "queue_declare"}
    assert queues == {worker.PARSE_QUEUE, worker.PARSED_QUEUE, worker.DEAD_LETTER_QUEUE}


def fake_run(*outcomes):
    # each call raises the next error, a None means the worker stopped normally
    calls = []

    def run_once(url, store):
        calls.append(url)
        outcome = outcomes[len(calls) - 1]
        if outcome:
            raise outcome

    return run_once, calls


def never_slept():
    waits = []
    return waits, waits.append


def test_reconnects_with_a_growing_wait_until_the_broker_is_back():
    down = pika.exceptions.AMQPConnectionError()
    run_once, calls = fake_run(down, down, down, None)
    waits, sleep = never_slept()
    worker.run_forever("amqp://x", None, run_once=run_once, sleep=sleep)
    assert len(calls) == 4
    assert waits == [1, 2, 4]


def test_wait_stops_growing_at_the_limit():
    down = pika.exceptions.StreamLostError()
    run_once, calls = fake_run(*([down] * 9), None)
    waits, sleep = never_slept()
    worker.run_forever("amqp://x", None, run_once=run_once, sleep=sleep)
    assert waits == [1, 2, 4, 8, 16, 32, 60, 60, 60]


def test_a_connection_that_lasted_resets_the_wait():
    down = pika.exceptions.ConnectionClosed(320, "gone")
    run_once, _ = fake_run(down, down, down, None)
    waits, sleep = never_slept()
    # the third run lasted longer than the limit, so the wait starts again from the first one
    times = iter([0, 1, 1, 2, 2, 100, 100, 101])
    worker.run_forever("amqp://x", None, run_once=run_once, sleep=sleep, clock=lambda: next(times))
    assert waits == [1, 2, 1]


@pytest.mark.parametrize("error", [socket.gaierror(-2, "Name or service not known"), ConnectionRefusedError(), TimeoutError()])
def test_network_errors_are_retried_too(error):
    # with the broker down its name may not resolve, and pika raises that error as it is
    run_once, calls = fake_run(error, None)
    waits, sleep = never_slept()
    worker.run_forever("amqp://x", None, run_once=run_once, sleep=sleep)
    assert len(calls) == 2
    assert waits == [1]


def test_a_bug_is_not_retried():
    run_once, calls = fake_run(RuntimeError("bug"))
    waits, sleep = never_slept()
    with pytest.raises(RuntimeError):
        worker.run_forever("amqp://x", None, run_once=run_once, sleep=sleep)
    assert len(calls) == 1
    assert waits == []


def test_reconnect_log_has_only_the_error_type(capsys):
    secret = pika.exceptions.AMQPConnectionError("amqp://user:hunter2@broker.internal:5672 refused")
    run_once, _ = fake_run(secret, None)
    worker.run_forever("amqp://x", None, run_once=run_once, sleep=lambda s: None)
    err = capsys.readouterr().err
    assert err.strip() == "level=warning error=AMQPConnectionError retry_in_s=1"
    assert "hunter2" not in err and "broker.internal" not in err


def test_amqps_url_checks_the_certificate_and_the_host():
    # what Amazon MQ needs: TLS on 5671 with the certificate checked, no extra code
    params = pika.URLParameters("amqps://user:pass@broker.example:5671/%2F")
    assert params.port == 5671
    assert params.ssl_options.context.verify_mode.name == "CERT_REQUIRED"
    assert params.ssl_options.context.check_hostname is True


# integration, needs docker compose up -d rabbitmq

def broker_is_up(host="localhost", port=5672) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


@pytest.mark.integration
@pytest.mark.skipif(not broker_is_up(), reason="no RabbitMQ on localhost:5672, run docker compose up -d rabbitmq")
def test_round_trip_with_a_real_broker():
    connection = pika.BlockingConnection(pika.URLParameters(worker.DEFAULT_URL))
    channel = connection.channel()
    try:
        worker.declare(channel)
        channel.confirm_delivery()
        for queue in (worker.PARSE_QUEUE, worker.PARSED_QUEUE, worker.DEAD_LETTER_QUEUE):
            channel.queue_purge(queue)

        correlation = str(uuid.uuid4())
        good = message(correlationId=correlation)
        channel.basic_publish(exchange="", routing_key=worker.PARSE_QUEUE, body=good)
        channel.basic_publish(exchange="", routing_key=worker.PARSE_QUEUE, body=b"broken")

        # the worker callback runs on what basic_get hands out, one message at a time
        store = sample_store()
        for _ in range(2):
            method, properties, body = channel.basic_get(worker.PARSE_QUEUE)
            worker.on_message(channel, method, properties, body, store)

        method, properties, body = channel.basic_get(worker.PARSED_QUEUE, auto_ack=True)
        reply = json.loads(body)
        assert reply["correlationId"] == correlation
        assert properties.correlation_id == correlation
        assert reply["result"]["status"] == "success"

        method, _, body = channel.basic_get(worker.DEAD_LETTER_QUEUE, auto_ack=True)
        assert body == b"broken"
        assert channel.queue_declare(worker.PARSE_QUEUE, passive=True).method.message_count == 0
    finally:
        connection.close()
