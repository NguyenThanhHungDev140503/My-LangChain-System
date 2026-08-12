# Project State

## Project Reference

See: `.planning/PROJECT.md` (updated 2026-08-12)

**Core value:** One trustworthy research-agent workflow that can retrieve evidence, retain approved knowledge, and make every write reviewable before execution.
**Current focus:** Phase 1 - Safe Service Foundation.

## Current Position

- Milestone: v1
- Phase: 1 of 6
- Status: Ready to plan
- Last completed: Project initialization

## Decisions

- FastAPI monolith serves REST, MCP, and dashboard.
- 9router is sole LLM gateway.
- LightRAG and Cognee writes require immutable proposal plus explicit admin approval.
- PostgreSQL is durable application/approval state; Redis is non-authoritative support state.
- Dashboard uses JWT-backed secure cookies; one admin bootstraps from environment only when DB empty.
- Quick Tunnel is development-only and dashboard must not rely on SSE.
- CodeBadger is optional/read-only and disabled by default in v1.

## Next Action

Run `$gsd-discuss-phase 1` or `$gsd-plan-phase 1`.
