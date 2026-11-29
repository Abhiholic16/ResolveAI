"""Authorization for the workspace projections exposed by this slice."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Actor(BaseModel):
    id: UUID
    organization_id: UUID
    display_name: str
    role: Literal["employee", "engineer", "admin"]


class Grant(BaseModel):
    capability: str
    queue_id: UUID | None
    queue_name: str | None


class Principal(BaseModel):
    actor: Actor
    grants: list[Grant]

    def allows(self, capability: str, queue_id: UUID | None = None) -> bool:
        return any(g.capability == capability and g.queue_id == queue_id for g in self.grants)

    def can_read_ticket(
        self, organization_id: UUID, owner_id: UUID, queue_id: UUID | None
    ) -> bool:
        """Base ticket visibility for future ticket reads, evaluated with live grants."""
        if self.actor.organization_id != organization_id:
            return False
        return (
            (self.actor.role == "employee" and self.actor.id == owner_id)
            or (self.actor.role == "engineer" and queue_id is not None
                and self.allows("queue.read", queue_id))
        )
