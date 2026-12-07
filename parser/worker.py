"""Queue mode. Run with python -m parser.worker

Consumes statement.parse and publishes to statement.parsed, as in docs/contrato-parser.md.
The reply is the same envelope with the contract json in result.

The message is acked only after the broker confirms the reply.
A message that cannot be processed goes to statement.parse.dlq so somebody can look at it.
Reprocessing the same message is safe, the parser writes nothing and gives the same json.
"""
import json
import os
import sys
import time

import pika
import pika.exceptions

from parser import log, pipeline, storage

PARSE_QUEUE = "statement.parse"
PARSED_QUEUE = "statement.parsed"
DEAD_LETTER_EXCHANGE = "statement.parse.dlx"
DEAD_LETTER_QUEUE = "statement.parse.dlq"

DEFAULT_URL = "amqp://guest:guest@localhost:5672/%2F"

# wait between attempts to reach the broker, it doubles up to the limit
FIRST_WAIT_S = 1
MAX_WAIT_S = 60

# envelope fields in the order of the contract, the reply keeps them and adds result
ENVELOPE = ("importId", "storageKey", "sha256", "correlationId")


class InvalidMessage(Exception):
    """The body is not the envelope of the contract."""


def decode(body: bytes) -> dict:
    try:
        message = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidMessage("body is not utf-8 json") from exc
    if not isinstance(message, dict):
        raise InvalidMessage("body is not a json object")
    for key in ENVELOPE:
        if not isinstance(message.get(key), str) or not message[key]:
            raise InvalidMessage(f"missing field {key}")
    if not storage.is_valid_key(message["storageKey"]):
        raise InvalidMessage("invalid storageKey")
    return message


def reply_body(message: dict, result: dict) -> bytes:
    # the sha256 of the message stays as it came, the result has the one we computed
    # when they differ the C# side decides, the parser takes no business decision
    envelope = {key: message[key] for key in ENVELOPE}
    envelope["result"] = result
    return json.dumps(envelope, ensure_ascii=False).encode("utf-8")


def handle(body: bytes, store, parse=None):
    message = decode(body)
    data = store.fetch(message["storageKey"])
    outcome = (parse or pipeline.parse_bytes)(data)
    return message, outcome, reply_body(message, outcome.result)


def ids_from(body: bytes) -> dict:
    # best effort, a broken body still gets a log line, just without the ids
    try:
        message = json.loads(body.decode("utf-8"))
    except Exception:
        return {}
    if not isinstance(message, dict):
        return {}
    ids = {}
    for key, field in (("correlationId", "correlation_id"), ("importId", "import_id")):
        value = message.get(key)
        # only short plain tokens, a uuid fits and free text from a broken message does not
        if isinstance(value, str) and 0 < len(value) <= 64 and value.replace("-", "").isalnum():
            ids[field] = value
    return ids


def declare(channel):
    # rejected messages go through the dead letter exchange into their own queue
    channel.exchange_declare(exchange=DEAD_LETTER_EXCHANGE, exchange_type="direct", durable=True)
    channel.queue_declare(queue=DEAD_LETTER_QUEUE, durable=True)
    channel.queue_bind(queue=DEAD_LETTER_QUEUE, exchange=DEAD_LETTER_EXCHANGE, routing_key=DEAD_LETTER_QUEUE)
    channel.queue_declare(queue=PARSE_QUEUE, durable=True, arguments={
        "x-dead-letter-exchange": DEAD_LETTER_EXCHANGE,
        "x-dead-letter-routing-key": DEAD_LETTER_QUEUE,
    })
    channel.queue_declare(queue=PARSED_QUEUE, durable=True)


def on_message(channel, method, properties, body: bytes, store, parse=None):
    start = time.monotonic()
    ids = ids_from(body)
    try:
        message, outcome, reply = handle(body, store, parse)
    except Exception as exc:
        # broken message, missing pdf in storage or a bug, it goes to the dead letter queue and we move on
        log.write(log.failure(exc, elapsed(start), **ids))
        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        return

    try:
        channel.basic_publish(
            exchange="",
            routing_key=PARSED_QUEUE,
            body=reply,
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
                correlation_id=message["correlationId"],
            ),
            mandatory=True,
        )
    except Exception as exc:
        # the broker did not take the reply, the message itself is fine so it goes back to the queue
        log.write(log.failure(exc, elapsed(start), **ids))
        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
        return

    # with publisher confirms basic_publish only returns after the broker accepted the reply
    channel.basic_ack(delivery_tag=method.delivery_tag)
    log.write(log.summary(outcome, elapsed(start), **ids))


def elapsed(start: float) -> int:
    return round((time.monotonic() - start) * 1000)


def run(url: str, store):
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    declare(channel)
    channel.confirm_delivery()
    # one message at a time, a big statement does not block others waiting on this worker
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(
        queue=PARSE_QUEUE,
        on_message_callback=lambda ch, method, props, body: on_message(ch, method, props, body, store),
    )
    try:
        channel.start_consuming()
    except KeyboardInterrupt:
        channel.stop_consuming()
    finally:
        if connection.is_open:
            connection.close()


def next_wait(wait_s: int) -> int:
    return min(wait_s * 2, MAX_WAIT_S)


def run_forever(url: str, store, run_once=None, sleep=time.sleep, clock=time.monotonic):
    """Runs until stopped, connecting again with a growing wait when the broker goes away.

    Only broker and network errors are retried. A bug or a missing bucket still stops the process,
    so a broken deploy shows up instead of looping quietly. The network errors matter because with
    the broker down its name may not resolve, and pika then raises the socket error as it is.
    """
    run_once = run_once or run
    wait_s = FIRST_WAIT_S
    while True:
        started = clock()
        try:
            run_once(url, store)
            return
        except (pika.exceptions.AMQPError, OSError) as exc:
            # a connection that lasted a while was healthy, so the next wait starts small again
            if clock() - started >= MAX_WAIT_S:
                wait_s = FIRST_WAIT_S
            log.write(log.reconnecting(exc, wait_s))
            sleep(wait_s)
            wait_s = next_wait(wait_s)


def main() -> int:
    # without a bucket the worker would nack every message, so it stops right away
    store = storage.from_env()
    try:
        run_forever(os.environ.get("RABBITMQ_URL", DEFAULT_URL), store)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
