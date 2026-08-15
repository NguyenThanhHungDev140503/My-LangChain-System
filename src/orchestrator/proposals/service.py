"""Proposal service layer for creating, listing, inspecting, and reviewing proposals."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.core.redaction import redact
from orchestrator.core.errors import (
    DownstreamRejectedError,
    ExecutionUncertainError,
    InvalidProposalPayloadError,
)
from orchestrator.db.models import AuditLog, Proposal, User
from orchestrator.observability.logging import log_event
from orchestrator.proposals.canonical import canonicalize_payload, verify_payload_hash
from orchestrator.proposals.executor import ProposalExecutor
from orchestrator.proposals.schemas import (
    AuditLogResponse,
    ProposalCreateRequest,
    ProposalDetailResponse,
    ProposalListResponse,
    ProposalSummaryResponse,
)


class ProposalService:
    """Service encapsulating proposal lifecycle management."""

    def __init__(self, executor: ProposalExecutor | None = None) -> None:
        self.executor = executor

    async def list_proposals(
        self,
        db: AsyncSession,
        status_filter: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ProposalListResponse:
        """List proposals with optional status filter and pagination."""
        query = select(Proposal)
        count_query = select(func.count()).select_from(Proposal)

        if status_filter:
            query = query.where(Proposal.status == status_filter)
            count_query = count_query.where(Proposal.status == status_filter)

        query = query.order_by(Proposal.created_at.desc()).limit(limit).offset(offset)

        total_res = await db.execute(count_query)
        total = total_res.scalar_one()

        res = await db.execute(query)
        proposals = res.scalars().all()

        summaries = [
            ProposalSummaryResponse(
                id=p.id,
                action_type=p.action_type,
                payload_preview=redact(p.payload),
                payload_hash=p.payload_hash,
                reason=p.reason,
                status=p.status,
                created_by_actor=p.created_by_actor,
                created_at=p.created_at,
                expires_at=p.expires_at,
            )
            for p in proposals
        ]

        return ProposalListResponse(
            proposals=summaries,
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_proposal_detail(
        self,
        db: AsyncSession,
        proposal_id: uuid.UUID,
    ) -> ProposalDetailResponse | None:
        """Get full proposal details, lazy updating expiry if needed."""
        stmt = select(Proposal).where(Proposal.id == proposal_id)
        res = await db.execute(stmt)
        proposal = res.scalar_one_or_none()

        if not proposal:
            return None

        now = datetime.now(timezone.utc)

        # Check lazy 24h expiry
        exp_time = proposal.expires_at
        if exp_time.tzinfo is None:
            exp_time = exp_time.replace(tzinfo=timezone.utc)

        if proposal.status == "pending" and exp_time < now:
            proposal.status = "expired"

            audit_log = AuditLog(
                id=uuid.uuid4(),
                event_type="proposal_expired",
                user_id=None,
                correlation_id=proposal.correlation_id,
                detail={
                    "proposal_id": str(proposal.id),
                    "action_type": proposal.action_type,
                    "reason": "Proposal expired lazily upon access",
                },
                created_at=now,
            )
            db.add(audit_log)
            await db.commit()
            await db.refresh(proposal)

            log_event(
                "proposal_expired",
                proposal_id=str(proposal.id),
                detail={
                    "action_type": proposal.action_type,
                },
            )

        # Fetch associated audit logs
        audit_stmt = (
            select(AuditLog)
            .where(
                AuditLog.detail["proposal_id"].as_string() == str(proposal.id) if hasattr(AuditLog.detail["proposal_id"], "as_string") else func.json_extract_path_text(AuditLog.detail, "proposal_id") == str(proposal.id)
            )
            .order_by(AuditLog.created_at.asc())
        )
        audit_res = await db.execute(audit_stmt)
        audit_logs = audit_res.scalars().all()

        audit_log_responses = [
            AuditLogResponse(
                id=log.id,
                event_type=log.event_type,
                user_id=log.user_id,
                correlation_id=log.correlation_id,
                detail=redact(log.detail),
                created_at=log.created_at,
            )
            for log in audit_logs
        ]

        return ProposalDetailResponse(
            id=proposal.id,
            action_type=proposal.action_type,
            payload=redact(proposal.payload),
            payload_preview=redact(proposal.payload),
            payload_hash=proposal.payload_hash,
            reason=proposal.reason,
            evidence=redact(proposal.evidence),
            status=proposal.status,
            created_by_user_id=proposal.created_by_user_id,
            created_by_actor=proposal.created_by_actor,
            approved_by_user_id=proposal.approved_by_user_id,
            rejection_reason=proposal.rejection_reason,
            execution_result=redact(proposal.execution_result),
            error_detail=redact(proposal.error_detail),
            correlation_id=proposal.correlation_id,
            trace_id=proposal.trace_id,
            created_at=proposal.created_at,
            expires_at=proposal.expires_at,
            updated_at=proposal.updated_at,
            audit_logs=audit_log_responses,
        )

    async def approve_proposal(
        self,
        db: AsyncSession,
        proposal_id: uuid.UUID,
        user: User,
        reason: str | None = None,
        correlation_id: str | None = None,
    ) -> Proposal:
        """Approve a proposal with row lock, tamper verification, and audit logging."""
        now = datetime.now(timezone.utc)
        stmt = select(Proposal).where(Proposal.id == proposal_id).with_for_update()
        res = await db.execute(stmt)
        proposal = res.scalar_one_or_none()

        if not proposal:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proposal '{proposal_id}' not found",
            )

        exp_time = proposal.expires_at
        if exp_time.tzinfo is None:
            exp_time = exp_time.replace(tzinfo=timezone.utc)

        if proposal.status == "pending" and exp_time < now:
            proposal.status = "expired"
            audit_log = AuditLog(
                id=uuid.uuid4(),
                event_type="proposal_expired",
                user_id=user.id,
                correlation_id=correlation_id or proposal.correlation_id,
                detail={
                    "proposal_id": str(proposal.id),
                    "action_type": proposal.action_type,
                    "reason": "Proposal expired prior to approval attempt",
                },
                created_at=now,
            )
            db.add(audit_log)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Proposal '{proposal_id}' has expired",
            )

        if proposal.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot approve proposal '{proposal_id}' in state '{proposal.status}'",
            )

        # Hash tamper verification
        if not verify_payload_hash(proposal.payload, proposal.payload_hash):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Payload SHA-256 hash verification failed: payload has been tampered with",
            )

        proposal.status = "executing" if self.executor else "approved"
        proposal.approved_by_user_id = user.id
        if self.executor:
            proposal.execution_key = str(uuid.uuid4())
            proposal.execution_started_at = now

        audit_log = AuditLog(
            id=uuid.uuid4(),
            event_type="proposal_approved",
            user_id=user.id,
            correlation_id=correlation_id or proposal.correlation_id,
            detail={
                "proposal_id": str(proposal.id),
                "action_type": proposal.action_type,
                "approved_by_user_id": str(user.id),
                "reason": reason,
            },
            created_at=now,
        )
        db.add(audit_log)

        # Synchronously execute downstream mutation if executor is provided
        if self.executor:
            await db.commit()
            await db.refresh(proposal)
            try:
                exec_result = await self.executor.execute(proposal)
                proposal.status = "executed"
                proposal.execution_result = exec_result

                exec_audit = AuditLog(
                    id=uuid.uuid4(),
                    event_type="proposal_executed",
                    user_id=user.id,
                    correlation_id=correlation_id or proposal.correlation_id,
                    detail={
                        "proposal_id": str(proposal.id),
                        "action_type": proposal.action_type,
                        "result": redact(exec_result),
                    },
                    created_at=datetime.now(timezone.utc),
                )
                db.add(exec_audit)

                await db.commit()
                await db.refresh(proposal)

                log_event(
                    "proposal_executed",
                    proposal_id=str(proposal.id),
                    detail={"action_type": proposal.action_type},
                )
            except (DownstreamRejectedError, InvalidProposalPayloadError) as exc:
                proposal.status = "failed"
                proposal.error_detail = str(exc)

                fail_audit = AuditLog(
                    id=uuid.uuid4(),
                    event_type="proposal_failed",
                    user_id=user.id,
                    correlation_id=correlation_id or proposal.correlation_id,
                    detail={
                        "proposal_id": str(proposal.id),
                        "action_type": proposal.action_type,
                        "error": str(exc),
                    },
                    created_at=datetime.now(timezone.utc),
                )
                db.add(fail_audit)

                await db.commit()
                await db.refresh(proposal)

                log_event(
                    "proposal_failed",
                    proposal_id=str(proposal.id),
                    detail={"action_type": proposal.action_type, "error": str(exc)},
                )

                public_detail = (
                    "Proposal payload is invalid"
                    if isinstance(exc, InvalidProposalPayloadError)
                    else "Proposal execution rejected by downstream service"
                )
                raise HTTPException(
                    status_code=(status.HTTP_400_BAD_REQUEST if isinstance(exc, InvalidProposalPayloadError) else status.HTTP_502_BAD_GATEWAY),
                    detail=public_detail,
                )
            except ExecutionUncertainError as exc:
                proposal.status = "execution_uncertain"
                proposal.error_detail = str(exc)
                db.add(AuditLog(
                    id=uuid.uuid4(), event_type="proposal_execution_uncertain", user_id=user.id,
                    correlation_id=correlation_id or proposal.correlation_id,
                    detail={"proposal_id": str(proposal.id), "action_type": proposal.action_type, "error": str(exc)},
                    created_at=datetime.now(timezone.utc),
                ))
                await db.commit()
                await db.refresh(proposal)
                raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Proposal execution outcome is uncertain")
            except Exception as exc:
                proposal.status = "execution_uncertain"
                proposal.error_detail = f"Unexpected execution failure: {type(exc).__name__}"
                db.add(AuditLog(
                    id=uuid.uuid4(),
                    event_type="proposal_execution_uncertain",
                    user_id=user.id,
                    correlation_id=correlation_id or proposal.correlation_id,
                    detail={
                        "proposal_id": str(proposal.id),
                        "action_type": proposal.action_type,
                        "error": proposal.error_detail,
                    },
                    created_at=datetime.now(timezone.utc),
                ))
                await db.commit()
                await db.refresh(proposal)
                raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Proposal execution outcome is uncertain")
        else:
            await db.commit()
            await db.refresh(proposal)

        log_event(
            "proposal_approved",
            proposal_id=str(proposal.id),
            detail={
                "action_type": proposal.action_type,
                "approved_by": user.email,
            },
        )

        return proposal

    async def reject_proposal(
        self,
        db: AsyncSession,
        proposal_id: uuid.UUID,
        user: User,
        reason: str,
        correlation_id: str | None = None,
    ) -> Proposal:
        """Reject a proposal with mandatory reason, row lock, and audit logging."""
        if not reason or not reason.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Rejection reason is required and cannot be blank",
            )

        now = datetime.now(timezone.utc)
        stmt = select(Proposal).where(Proposal.id == proposal_id).with_for_update()
        res = await db.execute(stmt)
        proposal = res.scalar_one_or_none()

        if not proposal:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proposal '{proposal_id}' not found",
            )

        exp_time = proposal.expires_at
        if exp_time.tzinfo is None:
            exp_time = exp_time.replace(tzinfo=timezone.utc)

        if proposal.status == "pending" and exp_time < now:
            proposal.status = "expired"
            audit_log = AuditLog(
                id=uuid.uuid4(),
                event_type="proposal_expired",
                user_id=user.id,
                correlation_id=correlation_id or proposal.correlation_id,
                detail={
                    "proposal_id": str(proposal.id),
                    "action_type": proposal.action_type,
                    "reason": "Proposal expired prior to rejection attempt",
                },
                created_at=now,
            )
            db.add(audit_log)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Proposal '{proposal_id}' has expired",
            )

        if proposal.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot reject proposal '{proposal_id}' in state '{proposal.status}'",
            )

        proposal.status = "rejected"
        proposal.rejection_reason = reason

        audit_log = AuditLog(
            id=uuid.uuid4(),
            event_type="proposal_rejected",
            user_id=user.id,
            correlation_id=correlation_id or proposal.correlation_id,
            detail={
                "proposal_id": str(proposal.id),
                "action_type": proposal.action_type,
                "rejected_by_user_id": str(user.id),
                "reason": reason,
            },
            created_at=now,
        )
        db.add(audit_log)

        await db.commit()
        await db.refresh(proposal)

        log_event(
            "proposal_rejected",
            proposal_id=str(proposal.id),
            detail={
                "action_type": proposal.action_type,
                "rejected_by": user.email,
                "reason": reason,
            },
        )

        return proposal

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


proposal_service = ProposalService()
