import logging
import signal
import threading
import time

from .models.programGeneration import ProgramOptions
from .utils import programJobs, programQueue
from .utils.programGenerator import generate_program
from .utils.weeklyReport.jobs import process_next_report

logger = logging.getLogger(__name__)

## Matches max_receive_count in infra/terraform; on this delivery SQS won't redeliver, it dead-letters
MAX_ATTEMPTS = 3
ERROR_BACKOFF_SECONDS = 5

stop_requested = False


def _request_stop(signum, frame):
    global stop_requested
    logger.info("Received signal %s, stopping after the current job", signum)
    stop_requested = True


def process_next() -> None:
    job = programQueue.receive()
    if job is None:
        return

    # At-least-once delivery: a duplicate or an expired job is acked and dropped
    if not programJobs.is_pending(job.job_id):
        programQueue.ack(job)
        return

    try:
        program = generate_program(ProgramOptions(**job.options))
    except Exception:
        logger.exception("Generating job %s failed (attempt %d)", job.job_id, job.receive_count)
        # The user hears now; the message stays unacked so the redrive policy dead-letters it for inspection
        if job.receive_count >= MAX_ATTEMPTS:
            programJobs.fail_job(job.job_id)
        # Before the last attempt, SQS redelivers the unacked message after the visibility timeout
        return

    programJobs.complete_job(job.job_id, program.model_dump())
    programQueue.ack(job)


def run_loop(name: str, step) -> None:
    while not stop_requested:
        try:
            step()
        except Exception:
            # A Redis or SQS outage shouldn't kill the worker; the unacked message comes back later
            logger.exception("%s iteration failed", name)
            time.sleep(ERROR_BACKOFF_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    # Both loops would otherwise build the cached boto3 client at the same moment, which can race
    programQueue._client()

    # Its own thread, so a fan-out of many users never delays a program someone is waiting on
    reports = threading.Thread(target=run_loop, args=("Weekly report", process_next_report), daemon=True)
    reports.start()

    logger.info("Program generation and weekly report worker started")
    run_loop("Program generation", process_next)
    reports.join()
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()
