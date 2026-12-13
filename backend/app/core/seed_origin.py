"""Where a seeded record came from (S2-001). Catalog and estimates import functions take
`origin: SeedOrigin | None`, so they never import the seeding module."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedOrigin:
    pack_id: str
    pack_version: int

    def audit_metadata(self) -> dict[str, str | int]:
        return {
            "source": "starter_pack",
            "pack_id": self.pack_id,
            "pack_version": self.pack_version,
        }
