-- Phase 4 durable execution claim fields.
-- Run once against an existing PostgreSQL database before deploying commit 01a3fd1+
-- or any release that reads/writes these ORM fields. This repository has no
-- migration runner; deployment automation must execute this file explicitly.

ALTER TABLE proposals
    ADD COLUMN IF NOT EXISTS execution_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS execution_started_at TIMESTAMPTZ;

CREATE UNIQUE INDEX IF NOT EXISTS uq_proposals_execution_key
    ON proposals (execution_key)
    WHERE execution_key IS NOT NULL;
