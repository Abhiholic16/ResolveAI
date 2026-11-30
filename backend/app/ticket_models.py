"""SQLAlchemy mappings for the ticket records owned by the foundation API."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, FetchedValue, Text, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class TicketBase(DeclarativeBase):
    pass


class Ticket(TicketBase):
    __tablename__ = "tickets"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    requester_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    summary: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    reported_impact: Mapped[str] = mapped_column(Text)
    device_hint: Mapped[str | None] = mapped_column(Text)
    service_hint: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    verified_impact: Mapped[str | None] = mapped_column(Text)
    verified_urgency: Mapped[str | None] = mapped_column(Text)
    effective_priority: Mapped[str | None] = mapped_column(Text)
    routing_policy_version: Mapped[str | None] = mapped_column(Text)
    queue_id: Mapped[UUID | None]
    assignee_id: Mapped[UUID | None]
    predecessor_id: Mapped[UUID | None]
    urgent_review: Mapped[bool] = mapped_column(server_default=FetchedValue())
    status: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    row_version: Mapped[int] = mapped_column(BigInteger, server_default=FetchedValue())
    generation: Mapped[int] = mapped_column(BigInteger, server_default=FetchedValue())
    requested_disposition: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


class TicketMessage(TicketBase):
    __tablename__ = "ticket_messages"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    ticket_id: Mapped[UUID]
    author_id: Mapped[UUID]
    audience: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    body: Mapped[str] = mapped_column(Text)
    wait_id: Mapped[UUID | None]
    advanced_wait: Mapped[bool] = mapped_column(server_default=FetchedValue())
    engineer_suggestion: Mapped[bool] = mapped_column(server_default=text('false'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


class DomainEvent(TicketBase):
    __tablename__ = "domain_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    ticket_id: Mapped[UUID]
    actor_id: Mapped[UUID | None]
    run_id: Mapped[UUID | None]
    type: Mapped[str] = mapped_column(Text)
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text)
    row_version: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


class AuditEvent(TicketBase):
    __tablename__ = "audit_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    ticket_id: Mapped[UUID]
    event_id: Mapped[UUID]
    correlation_id: Mapped[UUID]
    resource_id: Mapped[UUID]
    visibility: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


class Job(TicketBase):
    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    ticket_id: Mapped[UUID]
    event_id: Mapped[UUID]
    run_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    attempts: Mapped[int] = mapped_column(server_default=FetchedValue())
    fence: Mapped[int] = mapped_column(BigInteger, server_default=FetchedValue())
    lease_owner: Mapped[str | None] = mapped_column(Text)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
