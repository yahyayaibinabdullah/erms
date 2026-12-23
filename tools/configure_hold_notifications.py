"""Keep the original command and its default legal hold category."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.configure_notifications import configure, main as run_setup, register

__all__ = ["configure", "register_physical_requests", "main"]


def register_physical_requests(c, administrator_id):
    register(c, administrator_id, ["physical-request"])


def main():
    run_setup(legacy=True)


if __name__ == "__main__":
    main()
