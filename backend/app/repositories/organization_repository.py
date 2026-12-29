from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization


class OrganizationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, organization_id: uuid.UUID) -> Organization | None:
        return self.db.get(Organization, organization_id)

    def get_by_slug(self, slug: str) -> Organization | None:
        return self.db.scalar(select(Organization).where(Organization.slug == slug))

    def slug_exists(self, slug: str) -> bool:
        return self.db.scalar(select(Organization.id).where(Organization.slug == slug)) is not None

    def add(self, organization: Organization) -> Organization:
        self.db.add(organization)
        return organization
