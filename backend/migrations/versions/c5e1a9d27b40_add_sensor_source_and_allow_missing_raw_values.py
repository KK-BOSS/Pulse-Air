"""add sensor source and allow missing raw values

Revision ID: c5e1a9d27b40
Revises: 314a60dc081f
Create Date: 2026-12-05

- sensors.source: 'simulated' (default, so every existing sensor stays simulated) or
  'cpcb_historical' (archive of real CPCB station measurements imported from files).
- air_quality_readings: the six value columns accept NULL. NULL means "not measured in
  that hour" and is never replaced by 0. The ingestion API still requires all six values;
  only archived station data can contain NULL.
"""
from alembic import op
import sqlalchemy as sa

revision = "c5e1a9d27b40"
down_revision = "314a60dc081f"
branch_labels = None
depends_on = None

VALUE_COLUMNS = ("pm25", "pm10", "co", "no2", "temperature", "humidity")


def _foreign_keys(enabled):
    """Switch SQLite foreign-key enforcement on or off for this connection.

    SQLite ignores this PRAGMA while a transaction is open, and copying rows into the
    rebuilt table opens one. So any transaction is committed first (at both call sites
    the work done so far is complete), then the PRAGMA is applied. Without this the
    connection would keep foreign keys OFF after the migration.
    """
    raw = op.get_bind().connection.dbapi_connection
    if raw.in_transaction:
        raw.commit()
    raw.execute(f"PRAGMA foreign_keys={'ON' if enabled else 'OFF'}")


def _check_foreign_keys():
    broken = op.get_bind().execute(sa.text("PRAGMA foreign_key_check")).fetchall()
    if broken:
        raise RuntimeError(f"Foreign key check failed after the table rebuild: {broken[:3]}")


def upgrade():
    # SQLite rebuilds a table to change a column. processed_readings and aqi_records point at
    # these tables with ON DELETE RESTRICT, so the rebuild must run with foreign keys off
    # (the rows are copied unchanged). Nothing may run before this PRAGMA: it is ignored
    # inside an open transaction.
    _foreign_keys(False)
    with op.batch_alter_table("sensors", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column("source", sa.String(length=20), nullable=False, server_default="simulated")
        )
        batch_op.create_check_constraint(
            op.f("ck_sensors_source_valid"), "source IN ('simulated', 'cpcb_historical')"
        )
    with op.batch_alter_table("air_quality_readings", recreate="always") as batch_op:
        for name in VALUE_COLUMNS:
            batch_op.alter_column(name, existing_type=sa.Float(), nullable=True)
    _check_foreign_keys()
    _foreign_keys(True)


def downgrade():
    bind = op.get_bind()
    missing = bind.execute(sa.text(
        "SELECT COUNT(*) FROM air_quality_readings WHERE "
        + " OR ".join(f"{name} IS NULL" for name in VALUE_COLUMNS)
    )).scalar()
    archive = bind.execute(sa.text("SELECT COUNT(*) FROM sensors WHERE source != 'simulated'")).scalar()
    if missing or archive:
        raise RuntimeError(
            f"Cannot downgrade: {missing} readings have missing values and {archive} sensors are "
            "archive sensors. Remove the archive data first, otherwise it would be lost or corrupted."
        )
    _foreign_keys(False)
    with op.batch_alter_table("air_quality_readings", recreate="always") as batch_op:
        for name in VALUE_COLUMNS:
            batch_op.alter_column(name, existing_type=sa.Float(), nullable=False)
    with op.batch_alter_table("sensors", recreate="always") as batch_op:
        batch_op.drop_constraint(op.f("ck_sensors_source_valid"), type_="check")
        batch_op.drop_column("source")
    _check_foreign_keys()
    _foreign_keys(True)
