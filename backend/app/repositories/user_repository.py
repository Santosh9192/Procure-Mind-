from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email.strip().lower()))

    def get_in_org(self, *, user_id: uuid.UUID, organization_id: uuid.UUID) -> User | None:
        """Return the user only when it belongs to the given organization."""
        return self.db.scalar(
            select(User).where(User.id == user_id, User.organization_id == organization_id)
        )

    def list_in_org(
        self, *, organization_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[User], int]:
        total = self.db.scalar(
            select(func.count()).select_from(User).where(User.organization_id == organization_id)
        )
        rows = self.db.scalars(
            select(User)
            .where(User.organization_id == organization_id)
            .order_by(User.created_at, User.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(rows), int(total or 0)

    def count_other_active_admins(
        self, *, organization_id: uuid.UUID, exclude_user_id: uuid.UUID
    ) -> int:
        count = self.db.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.organization_id == organization_id,
                User.role == UserRole.ADMIN,
                User.is_active.is_(True),
                User.id != exclude_user_id,
            )
        )
        return int(count or 0)

    def add(self, user: User) -> User:
        self.db.add(user)
        return user
