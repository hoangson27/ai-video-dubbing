"""Persist active processing time without counting pauses, edits or restart downtime."""
import math
from time import monotonic, time as wall_time


MAX_MILLISECONDS = 2 ** 53 - 1
STOPPED_STATUSES = ('ready', 'paused', 'completed', 'cancelled', 'failed', 'interrupted')


def _number(value, default=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return default
    return value


def _milliseconds(value):
    return min(MAX_MILLISECONDS, int(_number(value)))


def recover_timing(job):
    """Freeze a dead worker's last durable snapshot, never invent an end time."""
    timing = job.get('timing')
    if not isinstance(timing, dict) or timing.get('status') != 'running':
        return
    anchor = _number(timing.get('active_since'), None)
    timing.update(
        elapsed_ms=_milliseconds(timing.get('elapsed_ms')),
        run_elapsed_ms=_milliseconds(timing.get('run_elapsed_ms')),
        active_since=None, finished_at=anchor, status='interrupted', interrupted=True,
    )


class RunTimer:
    def __init__(self, job):
        self.job = job
        previous = job.get('timing')
        previous = previous if isinstance(previous, dict) else {}
        now = wall_time()
        self.base_elapsed_ms = _milliseconds(previous.get('elapsed_ms'))
        self.started = monotonic()
        self.timing = {
            'started_at': _number(previous.get('started_at'), now),
            'finished_at': None,
            'elapsed_ms': self.base_elapsed_ms,
            'active_since': now,
            'run_started_at': now,
            'run_elapsed_ms': 0,
            'run_count': min(MAX_MILLISECONDS, _milliseconds(previous.get('run_count')) + 1),
            'status': 'running',
            'interrupted': previous.get('interrupted') is True,
        }
        job['timing'] = self.timing

    def snapshot(self):
        if self.timing['status'] != 'running':
            return
        elapsed = max(self.timing['run_elapsed_ms'], round(max(0, monotonic() - self.started) * 1000))
        self.timing.update(
            run_elapsed_ms=min(MAX_MILLISECONDS, elapsed),
            elapsed_ms=min(MAX_MILLISECONDS, self.base_elapsed_ms + elapsed),
            active_since=wall_time(),
        )

    def finish(self, status):
        self.snapshot()
        self.timing.update(
            status=status if status in STOPPED_STATUSES else 'ready',
            active_since=None, finished_at=wall_time(),
        )
