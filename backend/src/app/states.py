"""The lifecycle of a processing task: one list of states, one list of allowed moves."""

from enum import StrEnum


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Actor(StrEnum):
    WORKER = "worker"  # the worker that holds the lease
    REAPER = "reaper"  # the sweep that recovers work from dead workers


ALLOWED: dict[tuple[Status, Status], frozenset[Actor]] = {
    (Status.QUEUED, Status.RUNNING): frozenset({Actor.WORKER}),
    (Status.RUNNING, Status.SUCCEEDED): frozenset({Actor.WORKER}),
    (Status.RUNNING, Status.FAILED): frozenset({Actor.WORKER, Actor.REAPER}),
    (Status.RUNNING, Status.QUEUED): frozenset({Actor.WORKER, Actor.REAPER}),
}


class NotAllowed(Exception):
    pass


def check(current: Status, to: Status, actor: Actor) -> None:
    if actor not in ALLOWED.get((current, to), frozenset()):
        raise NotAllowed(f"{actor} may not move a task from {current} to {to}")
