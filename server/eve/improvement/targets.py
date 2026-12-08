# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M0: targets and immutable revisions (like ma_nguon-mau's improvement_store).

The owner captures a skill or an assistant: Eve keeps the exact bytes encrypted and pins
their hash. A later capture of changed bytes needs the generation the owner saw; capturing
the same bytes again points the target back to the matching earlier revision. Retiring stops
tracking and keeps history; canonical files are never touched here.
"""

from __future__ import annotations

from typing import Any, cast

from sqlalchemy import select

from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError
from eve.improvement.core import Core, check_event_key, generation, new_id
from eve.improvement.models import ImprovementRevision, ImprovementTarget


def target_view(row: ImprovementTarget) -> dict[str, Any]:
    return {
        "target_id": row.id,
        "kind": row.kind,
        "slug": row.slug,
        "canonical_ref": row.canonical_ref,
        "source_hash": row.source_hash,
        "status": row.status,
        "generation": row.generation,
        "revision_id": row.current_revision_id,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


class Targets:
    def __init__(self, core: Core) -> None:
        self.core = core

    def listing(self, kind: str | None = None) -> list[dict[str, Any]]:
        with self.core.read() as session:
            query = select(ImprovementTarget).where(ImprovementTarget.status == "live")
            if kind:
                query = query.where(ImprovementTarget.kind == kind)
            rows = session.scalars(query.order_by(ImprovementTarget.created_at)).all()
            out = []
            for row in rows:
                view = target_view(row)
                live = self.core.current_hash(row.kind, row.slug)
                view["drift"] = (
                    "missing" if live is None else ("changed" if live != row.source_hash else "")
                )
                out.append(view)
            return out

    def get(self, target_id: str) -> ImprovementTarget:
        with self.core.read() as session:
            row: ImprovementTarget | None = session.get(ImprovementTarget, target_id)
            if row is None:
                raise NotFoundError("target not found")
            session.expunge(row)
            return row

    def live_for(self, kind: str, slug: str) -> ImprovementTarget | None:
        with self.core.read() as session:
            row = session.scalars(
                select(ImprovementTarget).where(
                    ImprovementTarget.kind == kind,
                    ImprovementTarget.slug == slug,
                    ImprovementTarget.status == "live",
                )
            ).first()
            if row is not None:
                session.expunge(row)
            return cast("ImprovementTarget | None", row)

    def capture(
        self,
        kind: str,
        slug: str,
        *,
        event_key: str,
        actor: str,
        expected_generation: int | None = None,
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        if expected_generation is not None:
            generation(expected_generation)
        source = self.core.source(kind, slug)
        payload = {
            "kind": kind,
            "slug": slug,
            "hash": source.content_hash,
            "expected_generation": expected_generation,
        }
        with self.core.write() as session:
            again = self.core.replay(session, key, "capture", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            old = session.scalars(
                select(ImprovementTarget).where(
                    ImprovementTarget.kind == kind,
                    ImprovementTarget.canonical_ref == source.canonical_ref,
                    ImprovementTarget.status == "live",
                )
            ).first()
            if (
                old is not None
                and expected_generation is not None
                and old.generation != expected_generation
            ):
                raise ConflictError("the target changed in another tab")
            changed = old is not None and (
                old.source_hash != source.content_hash or old.identity != source.identity
            )
            if changed and expected_generation is None:
                raise ConflictError("the file changed since it was captured")
            if old is None and expected_generation is not None:
                raise ConflictError("this file is not tracked")
            now = utcnow()
            if old is not None and old.identity != source.identity:
                # Like ma_nguon-mau: another file (deleted and made again, or replaced) is
                # a new target; the old one and its history are retired.
                old.status, old.generation, old.updated_at = "retired", old.generation + 1, now
                old = None
            digest = self.core.blobs.write(source.content)
            if old is None:
                target = ImprovementTarget(
                    id=new_id("imt"),
                    kind=kind,
                    slug=slug,
                    canonical_ref=source.canonical_ref,
                    identity=source.identity,
                    source_hash=digest,
                    status="live",
                    generation=1,
                    created_at=now,
                    updated_at=now,
                )
                session.add(target)
                session.flush()
            else:
                target = old
                if changed:
                    target.source_hash = digest
                    target.generation += 1
                    target.updated_at = now
            existing = session.scalars(
                select(ImprovementRevision).where(
                    ImprovementRevision.target_id == target.id,
                    ImprovementRevision.content_hash == digest,
                )
            ).first()
            if existing is None:
                existing = ImprovementRevision(
                    id=new_id("imr"),
                    target_id=target.id,
                    parent_id=target.current_revision_id,
                    content_hash=digest,
                    byte_size=len(source.content),
                    created_at=now,
                )
                session.add(existing)
            target.current_revision_id = existing.id
            result = {
                "target_id": target.id,
                "revision_id": existing.id,
                "generation": target.generation,
                "source_hash": digest,
            }
            return self.core.record(session, key, "capture", payload, result, actor)

    def revisions(self, target_id: str) -> list[dict[str, Any]]:
        self.get(target_id)
        with self.core.read() as session:
            rows = session.scalars(
                select(ImprovementRevision)
                .where(ImprovementRevision.target_id == target_id)
                .order_by(ImprovementRevision.created_at)
            ).all()
            return [
                {
                    "revision_id": r.id,
                    "parent_id": r.parent_id,
                    "content_hash": r.content_hash,
                    "byte_size": r.byte_size,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]

    def revision_bytes(self, revision_id: str) -> bytes:
        with self.core.read() as session:
            row = session.get(ImprovementRevision, revision_id)
            if row is None:
                raise NotFoundError("revision not found")
            digest = row.content_hash
        return self.core.blobs.read(digest)

    def retire(
        self, target_id: str, *, expected_generation: int, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        generation(expected_generation)
        payload = {"target_id": target_id, "expected_generation": expected_generation}
        with self.core.write() as session:
            again = self.core.replay(session, key, "retire", payload)
            if again is not None:
                return again
            row = session.get(ImprovementTarget, target_id)
            if row is None:
                raise NotFoundError("target not found")
            if row.status != "live" or row.generation != expected_generation:
                raise ConflictError("the target changed in another tab")
            row.status, row.generation, row.updated_at = "retired", row.generation + 1, utcnow()
            result = {"target_id": row.id, "generation": row.generation, "status": "retired"}
            return self.core.record(session, key, "retire", payload, result, actor)
