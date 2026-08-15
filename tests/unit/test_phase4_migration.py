from pathlib import Path


def test_phase4_execution_claim_migration_is_deployment_safe():
    migration = Path("migrations/20260815_phase4_execution_claim.sql")
    sql = migration.read_text()
    assert "ALTER TABLE proposals" in sql
    assert "ADD COLUMN IF NOT EXISTS execution_key" in sql
    assert "ADD COLUMN IF NOT EXISTS execution_started_at" in sql
    assert "TIMESTAMPTZ" in sql.upper()
    assert "CREATE UNIQUE INDEX IF NOT EXISTS" in sql
