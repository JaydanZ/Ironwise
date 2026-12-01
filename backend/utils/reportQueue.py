import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from ..config import get_settings
from .programQueue import QueueError, _client

RECEIVE_WAIT_SECONDS = 20
SEND_BATCH_SIZE = 10


@dataclass
class ReportMessage:
    body: dict[str, Any]
    receive_count: int
    receipt_handle: str


def _queue_url() -> str:
    return get_settings().WEEKLY_REPORTS_QUEUE_URL


def _send(bodies: list[dict[str, Any]]) -> None:
    try:
        for start in range(0, len(bodies), SEND_BATCH_SIZE):
            batch = bodies[start:start + SEND_BATCH_SIZE]
            response = _client().send_message_batch(
                QueueUrl=_queue_url(),
                Entries=[{"Id": str(index), "MessageBody": json.dumps(body)} for index, body in enumerate(batch)],
            )
            if response.get("Failed"):
                raise QueueError(f"{len(response['Failed'])} report messages weren't sent")
    except (BotoCoreError, ClientError) as error:
        raise QueueError("Couldn't send report messages to the queue") from error


def send_fan_out(scheduled_time: str) -> None:
    _send([{"type": "fan_out", "scheduled_time": scheduled_time}])


def send_user_reports(user_ids: list[str], week_start: date) -> None:
    _send([{"type": "user_report", "user_id": user_id, "week_start": week_start.isoformat()} for user_id in user_ids])


def receive() -> ReportMessage | None:
    response = _client().receive_message(
        QueueUrl=_queue_url(),
        MaxNumberOfMessages=1,
        WaitTimeSeconds=RECEIVE_WAIT_SECONDS,
        MessageSystemAttributeNames=["ApproximateReceiveCount"],
    )
    messages = response.get("Messages", [])
    if not messages:
        return None

    message = messages[0]
    return ReportMessage(
        body=json.loads(message["Body"]),
        receive_count=int(message["Attributes"]["ApproximateReceiveCount"]),
        receipt_handle=message["ReceiptHandle"],
    )


def ack(message: ReportMessage) -> None:
    _client().delete_message(QueueUrl=_queue_url(), ReceiptHandle=message.receipt_handle)
