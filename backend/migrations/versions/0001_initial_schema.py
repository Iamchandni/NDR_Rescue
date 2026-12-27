"""Initial normalized NDR rescue schema."""

from alembic import op

from ndr_rescue.db import Base
from ndr_rescue import models  # noqa: F401

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)
    if bind.dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS shipment_timeline_no_update "
            "BEFORE UPDATE ON shipment_timeline_events BEGIN "
            "SELECT RAISE(ABORT, 'shipment_timeline_events is append-only'); END"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS shipment_timeline_no_delete "
            "BEFORE DELETE ON shipment_timeline_events BEGIN "
            "SELECT RAISE(ABORT, 'shipment_timeline_events is append-only'); END"
        )
    else:
        op.execute(
            "CREATE FUNCTION deny_shipment_timeline_mutation() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'shipment_timeline_events is append-only'; END; "
            "$$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER shipment_timeline_append_only BEFORE UPDATE OR DELETE "
            "ON shipment_timeline_events FOR EACH ROW "
            "EXECUTE FUNCTION deny_shipment_timeline_mutation()"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS shipment_timeline_no_update")
        op.execute("DROP TRIGGER IF EXISTS shipment_timeline_no_delete")
    else:
        op.execute("DROP TRIGGER IF EXISTS shipment_timeline_append_only ON shipment_timeline_events")
        op.execute("DROP FUNCTION IF EXISTS deny_shipment_timeline_mutation()")
    Base.metadata.drop_all(bind=bind, checkfirst=True)
