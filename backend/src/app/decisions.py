"""A candidate's status changes only after a person confirmed exactly that change.

The one place where LangGraph is used. The steps, each a node, follow the approval protocol:

    propose -> validate -> ask (saves the question) -> wait (only pauses)
        -> recheck (the world may have changed) -> execute (the only step with an effect)

No language model takes part: a recruiter asks for the change and a recruiter confirms it.
Nothing runs between the confirmation and the change except code that reads the saved values."""

import hashlib
import json
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal, TypedDict

# LangGraph brings a tracing client along. It must never send anything out.
os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import get_runtime
from langgraph.types import Command, interrupt
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import tenant, transaction
from app.models import Approval, AuditLog, Candidate, Decision, Document

UNDECIDED = "undecided"
STATUSES = ("shortlisted", "on_hold", "rejected", UNDECIDED)
SCHEMA = "checkpoints"
STEP_LIMIT = 12  # the longest way through has 6 steps

CHANGED = "The status was changed by someone else meanwhile. Look at it again."
GONE = "This resume was deleted meanwhile."
UNCHECKED = "Read the resume and confirm its text first."
SAME = "The candidate already has this status."


@dataclass(frozen=True)
class Person:
    """From the session, never from the request and never saved in the workflow."""

    org_id: uuid.UUID
    user_id: uuid.UUID


class State(TypedDict, total=False):
    """Saved while waiting. Ids and statuses only: nothing about the person in the resume."""

    candidate_id: str
    status: str
    approval_id: str
    previous: str
    args_hash: str
    approved: bool
    outcome: str
    reason: str


class NotPossible(Exception):
    """The change cannot even be asked for. The message is for the recruiter."""


def arguments(state: State) -> dict[str, str]:
    """What the person is asked about and what then runs both come from this function."""
    return {
        "candidate_id": state["candidate_id"],
        "status": state["status"],
        "previous": state["previous"],
        "approval_id": state["approval_id"],
    }


def hash_of(args: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()


def status_of(session: Session, org_id: uuid.UUID, candidate_id: uuid.UUID) -> str:
    latest = session.scalar(
        select(Decision.status)
        .where(Decision.org_id == org_id, Decision.candidate_id == candidate_id)
        .order_by(Decision.id.desc())
        .limit(1)
    )
    return latest or UNDECIDED


def audit(session: Session, org_id: uuid.UUID, actor: str, action: str, subject: uuid.UUID) -> None:
    session.execute(
        insert(AuditLog)
        .inline()
        .values(org_id=org_id, actor=actor, action=action, subject_id=subject)
    )


def make_tools(engine: Engine) -> list[BaseTool]:
    """Everything the workflow can do to the world. Each name is on exactly one list below."""

    @tool
    def read_candidate(candidate_id: str) -> dict[str, Any]:
        """The current status, and whether a person has checked the text."""
        person = get_runtime(Person).context
        with tenant(engine, person.org_id) as session:
            row = session.execute(
                select(Candidate.id, Document.checked_at)
                .outerjoin(
                    Document,
                    (Document.org_id == Candidate.org_id)
                    & (Document.resume_file_id == Candidate.resume_file_id),
                )
                .where(Candidate.org_id == person.org_id, Candidate.id == uuid.UUID(candidate_id))
            ).first()
            if row is None:
                return {"exists": False, "checked": False, "status": UNDECIDED}
            return {
                "exists": True,
                "checked": row.checked_at is not None,
                "status": status_of(session, person.org_id, row.id),
            }

    @tool
    def set_candidate_status(
        candidate_id: str, status: str, previous: str, approval_id: str
    ) -> dict[str, Any]:
        """Record the decision. The approval is the idempotency key: a repeat changes nothing."""
        person = get_runtime(Person).context
        org_id, candidate, approval = person.org_id, uuid.UUID(candidate_id), uuid.UUID(approval_id)
        with tenant(engine, org_id) as session:
            # Changes to one candidate take turns.
            session.execute(
                select(func.pg_advisory_xact_lock(func.hashtextextended(candidate_id, 2)))
            )
            if session.scalar(
                select(Decision.id).where(
                    Decision.org_id == org_id, Decision.approval_id == approval
                )
            ):
                return {"changed": True}
            # Once more, now that nobody else can change it.
            if status_of(session, org_id, candidate) != previous:
                return {"changed": False}
            decided_by = session.scalar(
                select(Approval.decided_by).where(
                    Approval.org_id == org_id, Approval.id == approval
                )
            )
            session.add(
                Decision(
                    org_id=org_id,
                    candidate_id=candidate,
                    approval_id=approval,
                    status=status,
                    decided_by=decided_by,
                )
            )
            session.flush()
            audit(session, org_id, f"user:{decided_by}", f"candidate.{status}", candidate)
            return {"changed": True}

    return [read_candidate, set_candidate_status]


RISKY = frozenset({"set_candidate_status"})
SAFE = frozenset({"read_candidate"})

Propose = Callable[[State], State]
Graph = CompiledStateGraph[State, Person, State, State]


def as_asked(state: State) -> State:
    return {"candidate_id": state["candidate_id"], "status": state["status"]}


def build(
    engine: Engine,
    saver: BaseCheckpointSaver[Any] | None,
    minutes: float = 15,
    propose: Propose = as_asked,
    tools: list[BaseTool] | None = None,
) -> Graph:
    by_name = {t.name: t for t in tools or make_tools(engine)}

    def look(candidate_id: str) -> dict[str, Any]:
        found: dict[str, Any] = by_name["read_candidate"].invoke({"candidate_id": candidate_id})
        return found

    def validate(state: State) -> State:
        if state["status"] not in STATUSES:
            raise NotPossible("There is no such status.")
        now = look(state["candidate_id"])
        if not now["exists"]:
            raise NotPossible(GONE)
        if not now["checked"]:
            raise NotPossible(UNCHECKED)
        if now["status"] == state["status"]:
            raise NotPossible(SAME)
        full: State = {**state, "approval_id": str(uuid.uuid4()), "previous": now["status"]}
        full["args_hash"] = hash_of(arguments(full))
        return full

    def ask(state: State, config: RunnableConfig) -> State:
        person = get_runtime(Person).context
        with tenant(engine, person.org_id) as session:
            session.execute(
                insert(Approval)
                .values(
                    id=uuid.UUID(state["approval_id"]),
                    org_id=person.org_id,
                    candidate_id=uuid.UUID(state["candidate_id"]),
                    thread_id=uuid.UUID(config["configurable"]["thread_id"]),
                    new_status=state["status"],
                    old_status=state["previous"],
                    args_hash=state["args_hash"],
                    requested_by=person.user_id,
                    expires_at=func.now() + timedelta(minutes=minutes),
                )
                .on_conflict_do_nothing()
            )
        return {}

    def wait(state: State) -> State:
        """Starts again from its first line after the pause, so it does nothing else."""
        name = "set_candidate_status"
        answer = interrupt(
            {
                "action_requests": [
                    {
                        "name": name,
                        "args": arguments(state),
                        "description": f"{state['previous']} to {state['status']}",
                    }
                ],
                "review_configs": [
                    {"action_name": name, "allowed_decisions": ["approve", "reject"]}
                ],
            }
        )
        return {"approved": answer["decisions"][0]["type"] == "approve"}

    def recheck(state: State) -> State:
        person = get_runtime(Person).context
        with tenant(engine, person.org_id) as session:
            row = session.get(Approval, uuid.UUID(state["approval_id"]))
        if row is None:
            return {"outcome": "stopped", "reason": GONE}
        if row.status != "approved" or row.args_hash != hash_of(arguments(state)):
            return {"outcome": "stopped", "reason": "This change was not confirmed."}
        now = look(state["candidate_id"])
        if not now["checked"]:
            return {"outcome": "stopped", "reason": UNCHECKED}
        if now["status"] != state["previous"]:
            return {"outcome": "stopped", "reason": CHANGED}
        return {}

    def execute(state: State) -> State:
        if by_name["set_candidate_status"].invoke(arguments(state))["changed"]:
            return {"outcome": "done"}
        return {"outcome": "stopped", "reason": CHANGED}

    def refuse(state: State) -> State:
        return {"outcome": "cancelled"}

    def after_wait(state: State) -> Literal["recheck", "refuse"]:
        return "recheck" if state["approved"] else "refuse"

    def after_recheck(state: State) -> Literal["execute", "__end__"]:
        return "__end__" if state.get("outcome") else "execute"

    graph = StateGraph(State, context_schema=Person)
    graph.add_node("propose", lambda state: propose(state))
    graph.add_node("validate", validate)
    graph.add_node("ask", ask)
    graph.add_node("wait", wait)
    graph.add_node("recheck", recheck)
    graph.add_node("execute", execute)
    graph.add_node("refuse", refuse)
    graph.add_edge(START, "propose")
    graph.add_edge("propose", "validate")
    graph.add_edge("validate", "ask")
    graph.add_edge("ask", "wait")
    graph.add_conditional_edges("wait", after_wait)
    graph.add_conditional_edges("recheck", after_recheck)
    graph.add_edge("execute", END)
    graph.add_edge("refuse", END)
    return graph.compile(checkpointer=saver)


Pool = ConnectionPool[Connection[dict[str, Any]]]


def _plain(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def make_pool(url: str) -> Pool:
    return ConnectionPool(
        _plain(url),
        min_size=0,
        max_size=5,
        open=True,
        timeout=10,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "connect_timeout": 5,
            "options": f"-c search_path={SCHEMA} -c statement_timeout=15000",
        },
    )


def make_checkpoint_tables(owner_url: str) -> None:
    """Part of `app.cli migrate`. Safe to repeat."""
    with Connection.connect(
        _plain(owner_url),
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
        options=f"-c search_path={SCHEMA}",
    ) as connection:
        PostgresSaver(connection).setup()


CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


def forget_threads(session: Session, threads: list[uuid.UUID]) -> None:
    """Delete saved workflows in the caller's transaction, together with what they belong to."""
    for table in CHECKPOINT_TABLES:
        session.execute(
            text(f"DELETE FROM {SCHEMA}.{table} WHERE thread_id = ANY(:ids)"),  # noqa: S608
            {"ids": [str(t) for t in threads]},
        )


class Decisions:
    """What the API uses. One per process."""

    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine = engine
        self.pool = make_pool(settings.database_url_app or "")
        self.graph = build(engine, PostgresSaver(self.pool), settings.approval_minutes)

    def close(self) -> None:
        self.pool.close()

    def _config(self, thread: uuid.UUID) -> RunnableConfig:
        return {"configurable": {"thread_id": str(thread)}, "recursion_limit": STEP_LIMIT}

    def request(self, person: Person, candidate_id: uuid.UUID, status: str) -> Approval:
        thread = uuid.uuid4()
        try:
            self.graph.invoke(
                {"candidate_id": str(candidate_id), "status": status},
                self._config(thread),
                context=person,
            )
        except NotPossible:
            with tenant(self.engine, person.org_id) as session:
                forget_threads(session, [thread])
            raise
        with tenant(self.engine, person.org_id) as session:
            return session.scalars(
                select(Approval).where(
                    Approval.org_id == person.org_id, Approval.thread_id == thread
                )
            ).one()

    def answer(self, person: Person, approval_id: uuid.UUID, approve: bool) -> Approval | None:
        """The first answer counts. Everyone who answers later is told what came of it."""
        mine = (Approval.org_id == person.org_id, Approval.id == approval_id)
        with tenant(self.engine, person.org_id) as session:
            # The organisation check comes first; the thread is not touched before it.
            if session.scalar(select(Approval.id).where(*mine)) is None:
                return None
            session.execute(
                update(Approval)
                .where(*mine, Approval.status == "pending", Approval.expires_at > func.now())
                .values(
                    status="approved" if approve else "rejected",
                    decided_by=person.user_id,
                    decided_at=func.now(),
                )
                .execution_options(synchronize_session=False)
            )
            session.execute(
                update(Approval)
                .where(*mine, Approval.status == "pending")
                .values(status="expired", outcome="expired")
                .execution_options(synchronize_session=False)
            )
        return self._finish(person, approval_id)

    def _finish(self, person: Person, approval_id: uuid.UUID) -> Approval | None:
        """Run the rest once. If a process died half way, the next answer catches up."""
        with tenant(self.engine, person.org_id) as turn:
            turn.execute(
                select(func.pg_advisory_xact_lock(func.hashtextextended(str(approval_id), 3)))
            )
            row = turn.get(Approval, approval_id)
            if row is None:
                return None
            if row.outcome is None:
                config = self._config(row.thread_id)
                kind = "approve" if row.status == "approved" else "reject"
                waiting = self.graph.get_state(config).next == ("wait",)
                step: Command[Any] | None = (
                    Command(resume={"decisions": [{"type": kind}]}) if waiting else None
                )
                result = self.graph.invoke(step, config, context=person)
                row.outcome, row.reason = result["outcome"], result.get("reason")
                if row.outcome != "done":
                    actor = f"user:{person.user_id}"
                    audit(turn, person.org_id, actor, f"decision.{row.outcome}", row.candidate_id)
            forget_threads(turn, [row.thread_id])
            turn.flush()
            return row


def close_overdue(engine: Engine) -> int:
    """For the worker: a question nobody answered is closed, and nothing else happens."""
    with transaction(engine) as session:
        late = session.execute(
            select(Approval.id, Approval.org_id)
            .where(
                Approval.status == "pending",
                Approval.outcome.is_(None),
                Approval.expires_at < func.now(),
            )
            .limit(100)
        ).all()
    closed = 0
    for approval_id, org_id in late:
        with tenant(engine, org_id) as session:
            row = session.execute(
                update(Approval)
                .where(
                    Approval.org_id == org_id,
                    Approval.id == approval_id,
                    Approval.status == "pending",
                )
                .values(status="expired", outcome="expired")
                .returning(Approval.thread_id, Approval.candidate_id)
                .execution_options(synchronize_session=False)
            ).first()
            if row:
                forget_threads(session, [row.thread_id])
                audit(session, org_id, "worker", "decision.expired", row.candidate_id)
                closed += 1
    return closed
