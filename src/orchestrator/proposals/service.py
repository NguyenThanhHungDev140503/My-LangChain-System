"""Proposal service layer for creating, listing, inspecting, and reviewing proposals."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.core.redaction import redact
from orchestrator.db.models import AuditLog, Proposal, User
from orchestrator.observability.logging import log_event
from orchestrator.proposals.canonical import canonicalize_payload
from orchestrator.proposals.schemas import ProposalCreateRequest


class ProposalService:
    """Service encapsulating proposal lifecycle management."""

    async def create_proposal(
        self,
        db: AsyncSession,
        req: ProposalCreateRequest,
        user: User | None,
        actor: str,
        correlation_id: str | None = None,
        trace_id: str | None = None,
    ) -> Proposal:
        """Create and persist a new pending proposal with canonical payload hash and 24h lifetime."""
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=24)

        canonical_bytes, payload_hash = canonicalize_payload(req.payload)

        proposal = Proposal(
            id=uuid.uuid4(),
            action_type=req.action_type,
            payload=req.payload,
            payload_hash=payload_hash,
            reason=req.reason,
            evidence=req.evidence,
            status="pending",
            created_by_user_id=user.id if user else None,
            created_by_actor=actor,
            correlation_id=correlation_id,
            trace_id=trace_id,
            created_at=now,
            expires_at=expires_at,
            updated_at=now,
        )
        db.add(proposal)

        redacted_payload = redact(req.payload)
        audit_log = AuditLog(
            id=uuid.uuid4(),
            event_type="proposal_created",
            user_id=user.id if user else None,
            correlation_id=correlation_id,
            detail={
                "proposal_id": str(proposal.id),
                "action_type": proposal.action_type,
                "payload_hash": proposal.payload_hash,
                "reason": proposal.reason,
                "actor": actor,
                "payload_preview": redacted_payload,
            },
            created_at=now,
        )
        db.add(audit_log)

        await db.commit()
        await db.refresh(proposal)

        log_event(
            "proposal",
            proposal_id=str(proposal.id),
            detail={
                "action_type": proposal.action_type,
                "payload_hash": proposal.payload_hash,
                "actor": actor,
            },
        )

        return proposal
