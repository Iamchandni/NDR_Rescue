"""Initial normalized NDR rescue schema."""

from alembic import op

from ndr_rescue.db import Base
from ndr_rescue import models  # noqa: F401

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)
    op.execute(
        """
        CREATE FUNCTION deny_shipment_timeline_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'shipment_timeline_events is append-only';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER shipment_timeline_append_only
        BEFORE UPDATE OR DELETE ON shipment_timeline_events
        FOR EACH ROW EXECUTE FUNCTION deny_shipment_timeline_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS shipment_timeline_append_only ON shipment_timeline_events")
    op.execute("DROP FUNCTION IF EXISTS deny_shipment_timeline_mutation()")
    Base.metadata.drop_all(bind=op.get_bind(), checkfirst=True)
