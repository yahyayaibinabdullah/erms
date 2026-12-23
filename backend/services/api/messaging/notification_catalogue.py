"""Share the approved categories with the installer and API.

Keep this module independent of API packages. The SQL generator uses the
Python standard library only.
"""

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

SEEDS = Path(__file__).resolve().parents[4] / "database" / "seeds"


@dataclass(frozen=True)
class Category:
    module: str
    label: str
    bilingual: bool

    def definitions(self):
        return import_module(".." + self.module, __package__).definitions()


CATEGORIES = {
    "hold": Category("hold_notifications", "legal hold", True),
    "disposition": Category("disposition.notifications", "disposition", True),
    "physical-request": Category(
        "physical_request_notifications", "physical request", True
    ),
    "space-wizard": Category("space_wizard_notifications", "Spaces", True),
}
ACTIVATABLE = tuple(key for key, category in CATEGORIES.items() if category.bilingual)
REGISTRATION_FILES = {
    key: SEEDS / f"{key}-notification-producers.sql" for key in CATEGORIES
}
