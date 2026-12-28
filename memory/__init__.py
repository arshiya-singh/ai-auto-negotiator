"""SQLite history for a single local buyer. No external actions."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from finance.models import Limits, Quote, Request


@dataclass(frozen=True)
class Review:
    thread_id: int
    draft_id: int
    body: str
    message_id: int


@dataclass(frozen=True)
class AdviceContext:
    thread_id: int
    version: int
    policy_revision: int
    last_message: int
    last_decision: int
    evidence_ids: tuple[int, ...]


class Store:
    """One workspace session. Writes serialize before checking versions."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            self.db.executescript(Path(__file__).with_name("schema.sql").read_text())
        elif version != 1:
            self.db.close()
            raise ValueError("Unsupported database version")
        self._review: Review | None = None
        self.selection = object()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    @contextmanager
    def _write(self):
        if self.db.in_transaction:
            yield
            return
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    def _one(self, sql: str, *args) -> sqlite3.Row:
        row = self.db.execute(sql, args).fetchone()
        if row is None:
            raise ValueError("Record not found or no longer current")
        return row

    def _insert(self, sql: str, *args) -> int:
        key = self.db.execute(sql, args).lastrowid
        if key is None:
            raise RuntimeError("No inserted record")
        return key

    def create_case(
        self,
        label: str,
        limits: Limits | None = None,
        *,
        simulation=False,
        preferences: dict | None = None,
    ) -> int:
        return self._insert(
            "INSERT INTO cases(label,mode,limits,preferences) VALUES (?,?,?,?)",
            label,
            "simulation" if simulation else "manual",
            (limits or Limits()).model_dump_json(),
            json.dumps(preferences or {}),
        )

    def update_limits(self, case_id: int, limits: Limits):
        self._one(
            """UPDATE cases SET limits=?, policy_revision=policy_revision+1
                     WHERE id=? AND status='open' RETURNING id""",
            limits.model_dump_json(),
            case_id,
        )

    def set_status(self, case_id: int, status: str):
        self._one(
            """UPDATE cases SET status=?, policy_revision=policy_revision+1
                     WHERE id=? RETURNING id""",
            status,
            case_id,
        )

    def delete_case(
        self, case_id: int, *, expected_threads: list[list[int]] | None = None
    ):
        with self._write():
            if expected_threads is not None:
                current = [
                    [row["thread_id"], row["versions"]]
                    for row in self.list_threads()
                    if row["case_id"] == case_id
                ]
                if not current or current != expected_threads:
                    raise ValueError("Case changed. Reload and review before deleting.")
            self.db.execute("DELETE FROM cases WHERE id=?", (case_id,))
            self._review = None

    def dealer(self, case_id: int, name: str) -> int:
        return self._insert(
            "INSERT INTO dealers(case_id,name) VALUES (?,?)", case_id, name
        )

    def thread(self, case_id: int, dealer_id: int, quote: Quote) -> int:
        vehicle = quote.vehicle
        key = (case_id, dealer_id, vehicle.vehicle_id, quote.kind)
        with self._write():
            self._one("SELECT id FROM cases WHERE id=? AND status='open'", case_id)
            self.db.execute(
                """INSERT INTO vehicles(case_id,vehicle_id,description)
                VALUES (?,?,?) ON CONFLICT DO NOTHING""",
                (case_id, vehicle.vehicle_id, vehicle.description),
            )
            self.db.execute(
                """INSERT INTO threads(case_id,dealer_id,vehicle_id,kind)
                VALUES (?,?,?,?) ON CONFLICT DO NOTHING""",
                key,
            )
            return self._one(
                """SELECT id FROM threads WHERE case_id=? AND dealer_id=?
                AND vehicle_id=? AND kind=?""",
                *key,
            )["id"]

    def import_dealer(
        self,
        case: str | int,
        name: str,
        request: Request,
        *,
        sources: dict[str, str] | None = None,
        simulation: bool = False,
    ) -> int:
        """A label creates a case; an ID adds a distinct dealer to an existing case."""
        with self._write():
            if isinstance(case, str):
                case = self.create_case(case, request.limits, simulation=simulation)
            else:
                if simulation:
                    raise ValueError("Create a separate simulation case")
                stored = self._one(
                    "SELECT limits FROM cases WHERE id=? AND status='open'", case
                )
                if (
                    "limits" in request.model_fields_set
                    and request.limits != Limits.model_validate_json(stored[0])
                ):
                    raise ValueError(
                        "A quote import cannot change existing case limits"
                    )
            dealer = self.dealer(case, name)
            thread = self.thread(case, dealer, request.quotes[0])
            self.append(thread, request, expected_version=0, sources=sources)
            return thread

    def add_alternative(
        self,
        origin: int,
        request: Request,
        *,
        dealer: str | None,
        sources: dict[str, str],
        expected_policy: int,
    ) -> int:
        """Keep the case limits. A missing dealer means reuse the selected dealer."""
        with self._write():
            parent = self._active(origin)
            if (
                parent["mode"] != "manual"
                or parent["policy_revision"] != expected_policy
            ):
                raise ValueError("Reopen the manual case before adding an alternative")
            if dealer is not None:
                return self.import_dealer(
                    parent["case_id"], dealer, request, sources=sources
                )
            thread = self.thread(
                parent["case_id"], parent["dealer_id"], request.quotes[0]
            )
            self.append(thread, request, expected_version=0, sources=sources)
            return thread

    def list_threads(self) -> list[dict]:
        return [
            dict(row)
            for row in self.db.execute("""
            SELECT c.id AS case_id,c.label,c.status,c.mode,t.id AS thread_id,
                   d.name AS dealer,t.vehicle_id,t.kind,COUNT(q.id) AS versions
            FROM cases c LEFT JOIN threads t ON t.case_id=c.id
            LEFT JOIN dealers d ON t.dealer_id=d.id
            LEFT JOIN quotes q ON t.id=q.thread_id
            GROUP BY c.id,t.id ORDER BY c.id,t.id""")
        ]

    def _active(self, thread_id: int):
        return self._one(
            """SELECT t.*,c.policy_revision,c.mode FROM threads t
            JOIN cases c ON c.id=t.case_id WHERE t.id=? AND c.status='open'""",
            thread_id,
        )

    def review_context(self, thread_id: int) -> dict:
        return dict(
            self._one(
                """SELECT c.label, d.name AS dealer, c.policy_revision
               FROM threads t JOIN cases c ON c.id=t.case_id
               JOIN dealers d ON d.id=t.dealer_id
               WHERE t.id=? AND c.status='open'""",
                thread_id,
            )
        )

    def pending_reply(self, thread_id: int, message_id: int) -> str:
        return self._one(
            """SELECT body FROM messages WHERE thread_id=? AND id=?
               AND author='dealer' AND pending=1""",
            thread_id,
            message_id,
        )[0]

    def append(
        self,
        thread_id: int,
        request: Request,
        *,
        expected_version: int,
        expected_policy: int | None = None,
        require_latest_reply: bool = False,
        source_message: int | None = None,
        sources: dict[str, str] | None = None,
    ):
        """Append confirmed terms only. The stored case, not the import, owns limits."""
        with self._write():
            thread = self._active(thread_id)
            if (
                expected_policy is not None
                and thread["policy_revision"] != expected_policy
            ):
                raise ValueError("Case policy changed; review the quote again")
            current = self._one(
                "SELECT COUNT(*) FROM quotes WHERE thread_id=?", thread_id
            )[0]
            if current != expected_version:
                raise ValueError("Quote history changed; reload before appending")
            if sources is not None and len(request.quotes) != 1:
                raise ValueError("Field sources belong to one quote")
            if require_latest_reply:
                if source_message is None or expected_policy is None:
                    raise ValueError("Missing reply context")
                self.check_pending(
                    thread_id, expected_version, expected_policy, source_message
                )
            if source_message is not None:
                if len(request.quotes) != 1:
                    raise ValueError("Confirm one quote per message")
                self.resolve_message(thread_id, source_message)
            for version, quote in enumerate(request.quotes, start=current + 1):
                if (quote.kind, quote.vehicle.vehicle_id) != (
                    thread["kind"],
                    thread["vehicle_id"],
                ):
                    raise ValueError("Quote belongs to another vehicle or transaction")
                self._insert(
                    """INSERT INTO quotes(thread_id,version,payload,source_message,sources)
                    VALUES (?,?,?,?,?)""",
                    thread_id,
                    version,
                    quote.model_dump_json(),
                    source_message,
                    json.dumps(sources or {}),
                )

    def quote_sources(self, thread_id: int, version: int) -> dict[str, str]:
        return json.loads(
            self._one(
                "SELECT sources FROM quotes WHERE thread_id=? AND version=?",
                thread_id,
                version,
            )[0]
        )

    def history(self, thread_id: int) -> Request:
        rows = self.db.execute(
            """SELECT q.payload,c.limits FROM quotes q
            JOIN threads t ON t.id=q.thread_id JOIN cases c ON c.id=t.case_id
            WHERE q.thread_id=? ORDER BY q.version""",
            (thread_id,),
        ).fetchall()
        if not rows:
            raise ValueError("No confirmed quotes in this thread")
        return Request.model_validate(
            {
                "quotes": [json.loads(r["payload"]) for r in rows],
                "limits": json.loads(rows[0]["limits"]),
            }
        )

    def receive(self, thread_id: int, redacted_text: str) -> int:
        with self._write():
            self._active(thread_id)
            return self._insert(
                """INSERT INTO messages(thread_id,origin,author,body,pending)
                VALUES (?,'manual','dealer',?,1)""",
                thread_id,
                redacted_text,
            )

    def resolve_message(self, thread_id: int, message_id: int):
        """Mark reviewed without changing quote terms (e.g. a rejection)."""
        self._one(
            """UPDATE messages SET pending=0 WHERE thread_id=? AND id=?
                  AND pending=1 RETURNING id""",
            thread_id,
            message_id,
        )

    def scripted_response(self, thread_id: int, version: int) -> str | None:
        """Only the most recent simulated reply to a draft on this exact quote."""
        row = self.db.execute(
            """SELECT m.body FROM messages m JOIN approvals a ON a.reply_id=m.id
               JOIN drafts r ON r.id=a.draft_id JOIN decisions d ON d.id=r.decision_id
               JOIN quotes q ON q.id=d.quote_id
               WHERE q.thread_id=? AND q.version=? AND m.thread_id=q.thread_id
               AND m.id=(SELECT MAX(id) FROM messages WHERE thread_id=q.thread_id)""",
            (thread_id, version),
        ).fetchone()
        return row[0] if row else None

    def check_pending(self, thread_id: int, version: int, policy: int, message: int):
        thread = self._active(thread_id)
        snapshot = self._one(
            """SELECT (SELECT COUNT(*) FROM quotes WHERE thread_id=?),
                      MAX(id), SUM(pending) FROM messages WHERE thread_id=?""",
            thread_id,
            thread_id,
        )
        if (
            tuple(snapshot) != (version, message, 1)
            or thread["policy_revision"] != policy
        ):
            raise ValueError("Reply context changed; review again")

    def acknowledge_reply(
        self, thread_id: int, version: int, policy: int, message: int
    ):
        with self._write():
            self.check_pending(thread_id, version, policy, message)
            self.resolve_message(thread_id, message)

    def quote_id(self, thread_id: int, version: int) -> int:
        return self._one(
            "SELECT id FROM quotes WHERE thread_id=? AND version=?", thread_id, version
        )["id"]

    def attach_market(
        self, thread_id: int, version: int, expected_id: int, report: dict
    ) -> int:
        """Never re-target a delayed search to a newer quote or another dealer."""
        with self._write():
            self._active(thread_id)
            if self.quote_id(thread_id, version) != expected_id:
                raise ValueError("Quote changed during research")
            if report.get("source") != "CarEdge MCP":
                raise ValueError(
                    "Only CarEdge snapshots can be attached as market evidence"
                )
            if report.get("status") != "ok" or not report.get("listings"):
                raise ValueError("No listings to save")
            return self.evidence(expected_id, "CarEdge MCP", report)

    def market_history(self, thread_id: int, version: int) -> list[dict]:
        quote_id = self.quote_id(thread_id, version)
        return [
            {"evidence_id": row["id"], "report": json.loads(row["facts"])}
            for row in self.db.execute(
                "SELECT id,facts FROM evidence WHERE quote_id=? AND source='CarEdge MCP' ORDER BY id",
                (quote_id,),
            )
        ]

    def evidence(self, quote_id: int, source: str, facts: dict) -> int:
        return self._insert(
            "INSERT INTO evidence(quote_id,source,facts) VALUES(?,?,?)",
            quote_id,
            source,
            json.dumps(facts),
        )

    def advice_context(self, thread_id: int) -> AdviceContext:
        """Capture what the strategist reviewed; no pending reply may be skipped."""
        thread = self._active(thread_id)
        quote = self._one(
            """SELECT id,version FROM quotes WHERE thread_id=? ORDER BY version DESC LIMIT 1""",
            thread_id,
        )
        messages = self._one(
            "SELECT COALESCE(MAX(id),0), MAX(pending) FROM messages WHERE thread_id=?",
            thread_id,
        )
        if messages[1]:
            raise ValueError("Review the pending dealer reply before requesting advice")
        decision = self._one(
            "SELECT COALESCE(MAX(id),0) FROM decisions WHERE quote_id=?", quote["id"]
        )
        evidence = self.db.execute(
            "SELECT id FROM evidence WHERE quote_id=? ORDER BY id", (quote["id"],)
        )
        return AdviceContext(
            thread_id,
            quote["version"],
            thread["policy_revision"],
            messages[0],
            decision[0],
            tuple(row[0] for row in evidence),
        )

    def record_advice(
        self, context: AdviceContext, action: str, explanation: str, body: str | None
    ) -> tuple[int, int | None]:
        """Atomically save local advice, never an approval or an outgoing message."""
        with self._write():
            if self.advice_context(context.thread_id) != context:
                raise ValueError("Strategy context changed; request fresh advice")
            decision = self.decide(
                context.thread_id,
                context.version,
                context.policy_revision,
                action,
                explanation,
                context.evidence_ids,
            )
            draft = self.draft(decision, body) if body is not None else None
            return decision, draft

    def decide(
        self,
        thread_id: int,
        version: int,
        policy_revision: int,
        action: str,
        explanation: str,
        evidence_ids: tuple[int, ...] = (),
    ) -> int:
        with self._write():
            thread = self._active(thread_id)
            q = self._one(
                "SELECT id,version FROM quotes WHERE thread_id=? ORDER BY version DESC LIMIT 1",
                thread_id,
            )
            if q["version"] != version or thread["policy_revision"] != policy_revision:
                raise ValueError("Stale decision context")
            decision = self._insert(
                """INSERT INTO decisions(quote_id,last_message,policy_revision,action,explanation)
                VALUES (?,(SELECT COALESCE(MAX(id),0) FROM messages WHERE thread_id=?),?,?,?)""",
                q["id"],
                thread_id,
                policy_revision,
                action,
                explanation,
            )
            for evidence in evidence_ids:
                self._one(
                    "SELECT id FROM evidence WHERE id=? AND quote_id=?",
                    evidence,
                    q["id"],
                )
                self._insert(
                    "INSERT INTO decision_evidence VALUES (?,?)", decision, evidence
                )
            return decision

    def draft(self, decision_id: int, body: str) -> int:
        if not body.strip():
            raise ValueError("Empty draft")
        return self._insert(
            """INSERT INTO drafts(decision_id,revision,body)
            SELECT ?,COUNT(*)+1,? FROM drafts WHERE decision_id=?""",
            decision_id,
            body,
            decision_id,
        )

    def timeline(self, thread_id: int) -> dict:
        context = dict(
            self._one(
                """SELECT t.*,c.label,c.mode,c.status,c.policy_revision
             FROM threads t JOIN cases c ON t.case_id=c.id WHERE t.id=?""",
                thread_id,
            )
        )
        queries = {
            "messages": "SELECT * FROM messages WHERE thread_id=? ORDER BY id",
            "quotes": "SELECT id,version,source_message,sources,created_at FROM quotes WHERE thread_id=? ORDER BY version",
            "evidence": "SELECT e.* FROM evidence e JOIN quotes q ON q.id=e.quote_id WHERE q.thread_id=? ORDER BY e.id",
            "decisions": "SELECT d.* FROM decisions d JOIN quotes q ON q.id=d.quote_id WHERE q.thread_id=? ORDER BY d.id",
            "drafts": """SELECT r.*,a.consumed_at FROM drafts r JOIN decisions d ON d.id=r.decision_id
                        JOIN quotes q ON q.id=d.quote_id LEFT JOIN approvals a ON a.draft_id=r.id
                        WHERE q.thread_id=? ORDER BY r.id""",
        }
        return {
            "context": context,
            **{
                name: [dict(row) for row in self.db.execute(sql, (thread_id,))]
                for name, sql in queries.items()
            },
        }

    def _current(self, thread_id: int, draft_id: int) -> Review:
        thread = self._active(thread_id)
        if thread["mode"] != "simulation":
            raise ValueError("Not a simulation case")
        row = self._one(
            """SELECT r.body, COALESCE((SELECT MAX(id) FROM messages WHERE thread_id=q.thread_id),0)
            FROM drafts r JOIN decisions d ON d.id=r.decision_id JOIN quotes q ON q.id=d.quote_id
            WHERE q.thread_id=? AND r.id=? AND d.policy_revision=?
              AND q.version=(SELECT MAX(version) FROM quotes WHERE thread_id=q.thread_id)
              AND d.id=(SELECT MAX(id) FROM decisions WHERE quote_id=q.id)
              AND r.revision=(SELECT MAX(revision) FROM drafts WHERE decision_id=d.id)
              AND NOT EXISTS (SELECT 1 FROM approvals WHERE draft_id=r.id)
              AND NOT EXISTS (SELECT 1 FROM messages WHERE thread_id=q.thread_id AND (pending=1 OR id>d.last_message))
              AND NOT EXISTS (SELECT 1 FROM evidence WHERE quote_id=q.id AND id NOT IN
                  (SELECT evidence_id FROM decision_evidence WHERE decision_id=d.id))""",
            thread_id,
            draft_id,
            thread["policy_revision"],
        )
        return Review(thread_id, draft_id, row[0], row[1])

    def select_thread(self, thread_id: int):
        self.selection = object()
        self._review = None
        return self.timeline(thread_id)

    def review(self, thread_id: int, draft_id: int) -> Review:
        self._review = None
        self._review = self._current(thread_id, draft_id)
        return self._review

    def simulate_advice(
        self,
        context: AdviceContext,
        action: str,
        explanation: str,
        body: str,
        scripted_reply: str,
    ) -> int:
        """Explicit approval of the displayed proposal. Save and consume it together."""
        with self._write():
            _, draft = self.record_advice(context, action, explanation, body)
            if draft is None or action not in ("clarify", "counter"):
                raise ValueError("No actionable draft")
            review = self.review(context.thread_id, draft)
            return self.approve_simulation(review, scripted_reply)

    def approve_simulation(self, review: Review, scripted_reply: str) -> int:
        """Explicit approval only. No network I/O or reusable authorization."""
        if self._review is not review:
            raise ValueError("Review this draft in the current session first")
        self._review = None
        with self._write():
            if review != self._current(review.thread_id, review.draft_id):
                raise ValueError("Conversation changed; review again")
            outgoing = self._insert(
                """INSERT INTO messages(thread_id,origin,author,body)
                VALUES (?,'simulation','buyer',?)""",
                review.thread_id,
                review.body,
            )
            reply = self._insert(
                """INSERT INTO messages(thread_id,origin,author,body,pending)
                VALUES (?,'simulation','dealer',?,1)""",
                review.thread_id,
                scripted_reply,
            )
            self._insert(
                "INSERT INTO approvals(draft_id,outbound_id,reply_id) VALUES (?,?,?)",
                review.draft_id,
                outgoing,
                reply,
            )
            return reply
