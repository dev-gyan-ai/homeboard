"""Files: client/sub visibility rules (S1-011 creates this stub; S1-012 owns it afterwards and
replaces the bodies, keeping the signatures)."""

from collections.abc import Sequence
from enum import StrEnum

from sqlalchemy import ColumnElement

from app.modules.files.models import ProjectFile


class Audience(StrEnum):
    CLIENT = "client"
    SUB = "sub"


def visible_to_audience(audience: Audience) -> ColumnElement[bool]:
    """SQL predicate on `ProjectFile`: shared with `audience`. Before folders exist, the file's
    own flag is the whole rule."""
    if audience is Audience.CLIENT:
        return ProjectFile.visible_to_client.is_(True)
    return ProjectFile.visible_to_subs.is_(True)


def is_visible(file_flag: bool, ancestor_flags: Sequence[bool]) -> bool:
    """A file is shared only if it and every folder above it are shared."""
    return file_flag and all(ancestor_flags)
