"""Provenance-tracked memory with write-time evidence checks and read-time
content validation (file bytes are hashed at verify; recall demotes entries
whose cited files changed since).


Every entry names its author, sources, and verification status. Source
pointers resolve mechanically at write time: a missing file, an unknown
receipt seq, or a URL without a snapshot lands the entry as `unverified`
with the reason recorded. No model judgment is involved.

Owner rule: only a DIFFERENT agent than the author, or a mechanical check,
can set an entry to `verified`. Self-verification is refused.

Expiry: `unverified` entries expire after their TTL. Entries derived from an
expired entry are flagged `derived-unverified`, never quietly kept.
`disputed` entries are quarantined from retrieval.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path

DEFAULT_TTL_SECONDS = 7 * 24 * 3600

STATUSES = ("unverified", "verified", "disputed", "expired",
            "derived-unverified")


class MemoryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def _locked(method):
    # One reentrant lock per memory: sqlite connections are not
    # thread-safe. RLock because write()/verify()/dispute() funnel
    # back through get().
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._mu:
            return method(self, *args, **kwargs)
    return wrapper


class Memory:
    def __init__(self, path: str | os.PathLike[str], *,
                 file_root: str | os.PathLike[str],
                 receipt_store=None, snapshot_dir=None,
                 mechanical_checks: frozenset = frozenset()):
        self.path = Path(path)
        self.root = Path(file_root).resolve()
        self.receipts = receipt_store
        self.snapshot_dir = Path(snapshot_dir) if snapshot_dir else None
        for check_id in mechanical_checks:
            if not check_id or not isinstance(check_id, str):
                raise MemoryError("BAD_FIELD", "check id must be non-empty")
            if check_id.startswith("mechanical:"):
                raise MemoryError("BAD_FIELD", "check ids carry no prefix")
        self.mechanical_checks = frozenset(mechanical_checks)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._mu = threading.RLock()
        self.db = sqlite3.connect(str(self.path),
                                  check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS entries ("
            " id TEXT PRIMARY KEY, author TEXT NOT NULL, text TEXT NOT NULL,"
            " sources TEXT NOT NULL, status TEXT NOT NULL,"
            " verified_by TEXT, reason TEXT,"
            " created_at REAL NOT NULL, expires_at REAL NOT NULL,"
            " derived_from TEXT NOT NULL, task_id TEXT NOT NULL DEFAULT '',"
            " verify_hashes TEXT NOT NULL DEFAULT '{}')")
        self.db.commit()

    @_locked
    def close(self) -> None:
        self.db.close()

    @_locked
    def check_source(self, source: dict, task_id: str = "") -> str | None:
        """Return None if the pointer resolves, else a reason string.

        Public so the tool-less critic can reuse the exact write-time check.
        """
        return self._resolve(source, task_id)

    def _resolve(self, source: dict, task_id: str = "") -> str | None:
        """Return None if the pointer resolves, else a reason string."""
        kind = source.get("kind")
        ref = source.get("ref")
        if kind == "file":
            if not isinstance(ref, str) or not ref:
                return "file ref must be a non-empty string"
            path_part, _, line_part = ref.partition(":")
            if line_part and not line_part.isdigit():
                return f"bad line anchor: {ref!r}"
            if not line_part.isdigit() or int(line_part) < 1:
                return f"file cite needs a line anchor: {ref!r}"
            candidate = (self.root / (path_part or ref)).resolve()
            try:
                candidate.relative_to(self.root)
            except ValueError:
                return f"file escapes root: {ref!r}"
            if not candidate.is_file():
                return f"file not found: {ref!r}"
            quote = source.get("quote", "")
            if not isinstance(quote, str) or len(quote) < 12:
                return f"file cite needs a 12+ char quote: {ref!r}"
            if len(quote) > 200:
                return f"file quote over 200 chars: {ref!r}"
            try:
                line = candidate.read_text(
                    encoding="utf-8").splitlines()[int(line_part) - 1]
            except (IndexError, OSError):
                return f"cited line out of range: {ref!r}"
            # Both sides stripped: a model copying the line verbatim
            # keeps its indentation, and that must pass. Stripping only
            # the line rejects exact copies (measured live).
            if not quote.strip() or quote.strip() not in line.strip():
                return f"quote not on its cited line: {ref!r}"
            return None
        if kind == "receipt":
            if self.receipts is None:
                return "no receipt store configured"
            if not isinstance(ref, int):
                return "receipt ref must be a seq int"
            target = None
            for receipt in self.receipts.read_all():
                if receipt.get("seq") == ref:
                    target = receipt
            if target is None:
                return f"unknown receipt seq: {ref}"
            if "settles" not in target:
                return f"receipt seq {ref} is a log line, not settled work"
            if target.get("outcome") != "ok":
                return (f"receipt seq {ref} settled"
                        f" {target.get('outcome')}, not ok")
            if task_id and target.get("task_id") != task_id:
                return (f"receipt seq {ref} belongs to task"
                        f" {target.get('task_id')!r}")
            return None
        if kind == "url":
            return self._resolve_url(ref, source)
        return f"unknown source kind: {kind!r}"

    @staticmethod
    def _squash(text: str) -> str:
        return " ".join(text.split())

    def _resolve_url(self, ref, source: dict) -> str | None:
        """ADR-003 D1: a URL citation is a quote inside a stored
        snapshot. The hash names immutable bytes; the quote must sit
        in them verbatim after whitespace normalization. Whether this
        task fetched those bytes is read-to-cite, checked by the
        critic as for files."""
        if not isinstance(ref, str) or not ref:
            return "url ref must be a non-empty string"
        quote = source.get("quote", "")
        if not isinstance(quote, str) or len(quote) < 12:
            return f"url cite needs a 12+ char quote: {ref!r}"
        if len(quote) > 200:
            return f"url quote over 200 chars: {ref!r}"
        snapshot = source.get("snapshot", "")
        # The hash comes from the model: strict shape first, so it can
        # never become a path traversal into the snapshot directory.
        if not isinstance(snapshot, str) or not re.fullmatch(
                r"[0-9a-f]{64}", snapshot):
            return f"url cite needs a snapshot hash: {ref!r}"
        if self.snapshot_dir is None:
            return "no snapshot directory configured"
        path = self.snapshot_dir / "snapshots" / f"{snapshot}.json"
        try:
            raw = path.read_bytes()
        except OSError:
            return f"no snapshot {snapshot[:12]}… for {ref!r}"
        if hashlib.sha256(raw).hexdigest() != snapshot:
            return f"snapshot {snapshot[:12]}… does not match its hash"
        try:
            stored = json.loads(raw.decode("utf-8"))
        except ValueError:
            return f"snapshot {snapshot[:12]}… is not JSON"
        if ref not in (stored.get("url"), stored.get("final_url")):
            return f"snapshot {snapshot[:12]}… is for another URL"
        text = stored.get("text", "")
        if not isinstance(text, str):
            return f"snapshot {snapshot[:12]}… has no text"
        if not self._squash(quote) or self._squash(quote) not in \
                self._squash(text):
            return f"quote not in snapshot {snapshot[:12]}…"
        return None

    @_locked
    def write(self, author: str, text: str, sources: list[dict], *,
              derived_from: list[str] | None = None,
              ttl_seconds: int = DEFAULT_TTL_SECONDS,
              task_id: str = "") -> dict:
        if not author or not isinstance(author, str):
            raise MemoryError("BAD_FIELD", "author must be a non-empty string")
        if not text or not isinstance(text, str):
            raise MemoryError("BAD_FIELD", "text must be a non-empty string")
        if not isinstance(sources, list):
            raise MemoryError("BAD_FIELD", "sources must be a list")
        derived_from = list(derived_from or [])
        for parent in derived_from:
            row = self.db.execute(
                "SELECT status FROM entries WHERE id=?", (parent,)).fetchone()
            if row is None:
                raise MemoryError("UNKNOWN_ENTRY", f"unknown parent {parent!r}")
        failures = []
        for source in sources:
            if not isinstance(source, dict):
                failures.append("source must be an object")
                continue
            reason = self._resolve(source, task_id)
            if reason is not None:
                failures.append(reason)
        entry_id = "mem_" + uuid.uuid4().hex[:16]
        now = time.time()
        if failures:
            status, reason = "unverified", "; ".join(failures)
        else:
            status, reason = "unverified", ""
        tainted = [p for p in derived_from if self._is_tainted(p)]
        if tainted:
            status = "derived-unverified"
            note = f"derived from expired/unverified: {', '.join(tainted)}"
            reason = f"{reason}; {note}" if reason else note
        self.db.execute(
            "INSERT INTO entries (id, author, text, sources, status,"
            " verified_by, reason, created_at, expires_at, derived_from,"
            " task_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (entry_id, author, text, json.dumps(sources), status, None,
             reason, now, now + ttl_seconds, json.dumps(derived_from),
             task_id))
        self.db.commit()
        return self.get(entry_id)

    def _is_tainted(self, entry_id: str) -> bool:
        row = self.db.execute(
            "SELECT status FROM entries WHERE id=?", (entry_id,)).fetchone()
        return row is not None and row[0] in ("expired", "derived-unverified",
                                              "disputed")

    @_locked
    def get(self, entry_id: str) -> dict:
        row = self.db.execute(
            "SELECT id, author, text, sources, status, verified_by, reason,"
            " created_at, expires_at, derived_from, task_id"
            " FROM entries WHERE id=?",
            (entry_id,)).fetchone()
        if row is None:
            raise MemoryError("UNKNOWN_ENTRY", f"unknown entry {entry_id!r}")
        return {"id": row[0], "author": row[1], "text": row[2],
                "sources": json.loads(row[3]), "status": row[4],
                "verified_by": row[5], "reason": row[6],
                "created_at": row[7], "expires_at": row[8],
                "derived_from": json.loads(row[9]), "task_id": row[10]}

    @_locked
    def verify(self, entry_id: str, verifier: str, *,
               mechanical: bool = False) -> dict:
        """Mark verified. Verifier must differ from the author. Mechanical
        checks pass mechanical=True AND a registered id; the flag alone or
        a 'mechanical:'-prefixed string proves nothing. Disputed entries
        and entries with no sources can never verify. Sources re-resolve
        first."""
        entry = self.get(entry_id)
        if entry["status"] == "verified":
            raise MemoryError("BAD_STATE", "entry is already verified")
        if entry["status"] == "disputed":
            raise MemoryError("DISPUTED",
                              "disputed entries cannot verify; write a new one")
        if not entry["sources"]:
            raise MemoryError("NO_SOURCES",
                              "a claim with no sources cannot verify")
        if not verifier or not isinstance(verifier, str):
            raise MemoryError("BAD_FIELD", "verifier must be a non-empty string")
        if verifier.startswith("mechanical:"):
            raise MemoryError("MECHANICAL_SPOOF",
                              "prefixed verifier strings are never accepted")
        if mechanical and verifier not in self.mechanical_checks:
            raise MemoryError("UNREGISTERED_CHECK",
                              f"{verifier!r} is not a registered check")
        if verifier == entry["author"]:
            raise MemoryError("SELF_VERIFY",
                              "author cannot verify its own entry")
        # A note built on other notes is only as good as they are: a
        # tainted entry never verifies, and every parent must be
        # verified now, not merely when the child was written.
        if entry["status"] == "derived-unverified":
            raise MemoryError("TAINTED",
                              "entry derives from an expired, disputed or"
                              " unverified ancestor")
        for parent in entry["derived_from"]:
            row = self.db.execute(
                "SELECT status FROM entries WHERE id=?",
                (parent,)).fetchone()
            if row is None or row[0] != "verified":
                raise MemoryError(
                    "UNVERIFIED_PARENT",
                    f"parent {parent!r} is"
                    f" {row[0] if row else 'missing'}, not verified")
        stale = []
        for source in entry["sources"]:
            reason = self._resolve(source, entry.get("task_id", ""))
            if reason is not None:
                stale.append(reason)
        if stale:
            self.db.execute(
                "UPDATE entries SET status='disputed', reason=? WHERE id=?",
                ("stale evidence at verify: " + "; ".join(stale), entry_id))
            self._taint_dependents({entry_id}, "ancestor disputed")
            self.db.commit()
            raise MemoryError("STALE_EVIDENCE", "; ".join(stale))
        hashes = {}
        for source in entry["sources"]:
            if source.get("kind") == "file":
                ref = source.get("ref", "")
                hashes[ref] = self._file_hash(ref)
        self.db.execute(
            "UPDATE entries SET status='verified', verified_by=?,"
            " verify_hashes=? WHERE id=?",
            (verifier, json.dumps(hashes), entry_id))
        self.db.commit()
        return self.get(entry_id)

    def _file_hash(self, ref: str) -> str:
        # Anchored cites hash their file: the anchor locates, the file
        # is what changed-or-not since verification.
        path = (self.root / ref.partition(":")[0]).resolve()
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @_locked
    def dispute(self, entry_id: str, by: str, reason: str) -> dict:
        """Quarantine an entry and taint everything built on it: a
        disputed parent propagates exactly as an expired one does."""
        self.get(entry_id)
        self.db.execute(
            "UPDATE entries SET status='disputed', reason=? WHERE id=?",
            (f"disputed by {by}: {reason}", entry_id))
        self._taint_dependents({entry_id}, "ancestor disputed")
        self.db.commit()
        return self.get(entry_id)

    def _taint_dependents(self, roots: set, why: str) -> int:
        """Flag every live descendant of roots derived-unverified,
        transitively. Caller holds the lock and commits."""
        flagged = 0
        tainted = set(roots)
        while tainted:
            batch = list(tainted)
            tainted = set()
            dependents = self.db.execute(
                "SELECT id, derived_from FROM entries"
                " WHERE status NOT IN ('expired','disputed',"
                " 'derived-unverified')").fetchall()
            for entry_id, raw in dependents:
                parents = json.loads(raw)
                if any(p in batch for p in parents):
                    self.db.execute(
                        "UPDATE entries SET status='derived-unverified',"
                        " reason=reason || ? WHERE id=?",
                        (f" | {why}", entry_id))
                    flagged += 1
                    tainted.add(entry_id)
        return flagged

    @_locked
    def expire_sweep(self, now: float | None = None) -> dict:
        """Expire stale entries; flag their dependents. Returns counts."""
        now = time.time() if now is None else now
        rows = self.db.execute(
            "SELECT id FROM entries WHERE status='unverified'"
            " AND expires_at <= ?", (now,)).fetchall()
        expired = [r[0] for r in rows]
        for entry_id in expired:
            self.db.execute("UPDATE entries SET status='expired' WHERE id=?",
                            (entry_id,))
        flagged = self._taint_dependents(set(expired), "ancestor expired")
        self.db.commit()
        return {"expired": len(expired), "flagged": flagged}

    @_locked
    def recall(self, *, include_unverified: bool = False) -> list[dict]:
        """Retrieve entries. Disputed and expired are never returned.

        Verified entries revalidate their cited file bytes on the way out;
        entries whose files changed since verification are demoted to
        disputed and skipped.
        """
        rows = self.db.execute(
            "SELECT id FROM entries WHERE status NOT IN"
            " ('disputed','expired') ORDER BY created_at").fetchall()
        out = []
        for (entry_id,) in rows:
            entry = self.get(entry_id)
            if entry["status"] == "verified" and not self._content_holds(entry):
                self.db.execute(
                    "UPDATE entries SET status='disputed',"
                    " reason='cited file changed after verification'"
                    " WHERE id=?", (entry_id,))
                self._taint_dependents({entry_id}, "ancestor disputed")
                self.db.commit()
                continue
            if entry["status"] == "verified" or (
                    include_unverified and entry["status"] in
                    ("unverified", "derived-unverified")):
                out.append(entry)
        return out

    def _content_holds(self, entry: dict) -> bool:
        row = self.db.execute(
            "SELECT verify_hashes FROM entries WHERE id=?",
            (entry["id"],)).fetchone()
        pinned = json.loads(row[0]) if row else {}
        for source in entry["sources"]:
            if source.get("kind") != "file":
                continue
            ref = source.get("ref", "")
            if ref not in pinned:
                return False
            try:
                if self._file_hash(ref) != pinned[ref]:
                    return False
            except OSError:
                return False
        return True
