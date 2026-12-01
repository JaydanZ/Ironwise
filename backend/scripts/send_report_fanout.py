import argparse
from datetime import datetime, timezone

from ..utils import reportQueue


def main() -> None:
    parser = argparse.ArgumentParser(description="Queue a weekly report fan-out, as the Friday schedule does.")
    parser.add_argument(
        "--scheduled-time",
        default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        help="ISO time the schedule fired at; the report covers the Friday-to-Thursday week before it",
    )
    args = parser.parse_args()
    reportQueue.send_fan_out(args.scheduled_time)
    print(f"Queued a weekly report fan-out for {args.scheduled_time}")


if __name__ == "__main__":
    main()
