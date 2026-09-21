"""Persistent project workspaces — named collections of reference documents.

See :mod:`app.projects.store` for the storage contract and the CUI
position that shapes it.
"""

from app.projects.store import (
    ProjectRecord,
    ProjectStore,
    StoredDocument,
    project_root,
)

__all__ = [
    "ProjectRecord",
    "ProjectStore",
    "StoredDocument",
    "project_root",
]
