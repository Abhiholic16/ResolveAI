"""Protect ticket history and serialize grant changes with ticket writes."""

from alembic import op

revision = "0004_ticket_history_guards"
down_revision = "0003_tickets"
branch_labels = None
depends_on = None

HISTORY = ("domain_events", "audit_events", "ticket_messages", "ticket_assignments",
           "triage_decisions", "ticket_outcomes", "request_idempotency")


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION reject_ticket_history_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Ticket history is append-only';
        END;
        $$;
        CREATE FUNCTION lock_ticket_access_policy() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.organization_id <> NEW.organization_id THEN
                RAISE EXCEPTION 'Access records cannot change organization';
            END IF;
            IF TG_OP = 'DELETE' THEN
                PERFORM id FROM organizations WHERE id = OLD.organization_id FOR UPDATE;
                RETURN OLD;
            END IF;
            PERFORM id FROM organizations WHERE id = NEW.organization_id FOR UPDATE;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER guard_grant_changes BEFORE INSERT OR UPDATE OR DELETE ON grants
            FOR EACH ROW EXECUTE FUNCTION lock_ticket_access_policy();
        CREATE TRIGGER guard_user_access_changes BEFORE UPDATE OF role, active ON users
            FOR EACH ROW EXECUTE FUNCTION lock_ticket_access_policy();
    """)
    for table in HISTORY:
        op.execute(f"""CREATE TRIGGER append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION reject_ticket_history_change()""")


def downgrade() -> None:
    for table in HISTORY:
        op.execute(f"DROP TRIGGER append_only ON {table}")
    op.execute("""
        DROP TRIGGER guard_grant_changes ON grants;
        DROP TRIGGER guard_user_access_changes ON users;
        DROP FUNCTION lock_ticket_access_policy();
        DROP FUNCTION reject_ticket_history_change();
    """)
