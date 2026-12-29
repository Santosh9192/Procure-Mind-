"""Local-disk document storage, isolated per organization."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from app.core.config import get_settings


class LocalFileStorage:
    """Stores files as ``orgs/<org_id>/documents/<document_id>/original.<ext>``.

    The storage key never contains client-supplied path parts, so a crafted
    file name cannot escape the storage directory.
    """

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()

    def _resolve(self, storage_key: str) -> Path:
        path = (self.base_dir / storage_key).resolve()
        if path != self.base_dir and self.base_dir not in path.parents:
            raise ValueError("Invalid storage key.")
        return path

    def save(
        self, *, organization_id: uuid.UUID, document_id: uuid.UUID, extension: str, data: bytes
    ) -> str:
        storage_key = f"orgs/{organization_id}/documents/{document_id}/original{extension}"
        return self.save_raw(storage_key, data)

    def save_raw(self, storage_key: str, data: bytes) -> str:
        """Write bytes to an explicit storage key (used by knowledge documents)."""
        target = self._resolve(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_bytes(data)
            os.replace(temp_path, target)
        finally:
            if temp_path.exists():
                temp_path.unlink()
        return storage_key

    def read(self, storage_key: str) -> bytes:
        return self._resolve(storage_key).read_bytes()

    def exists(self, storage_key: str) -> bool:
        return self._resolve(storage_key).is_file()

    def delete(self, storage_key: str) -> None:
        self._resolve(storage_key).unlink(missing_ok=True)


def get_storage() -> LocalFileStorage:
    return LocalFileStorage(get_settings().storage_path)
