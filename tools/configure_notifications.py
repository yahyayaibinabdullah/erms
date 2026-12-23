"""Register notification types and optionally activate selected categories."""

import argparse
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.api.messaging.notification_catalogue import (
    ACTIVATABLE,
    CATEGORIES,
    REGISTRATION_FILES,
)
from backend.services.api.messaging.notification_defaults import configure


def register(c, administrator_id, features):
    """Register missing types and check the contracts in one transaction."""
    from backend.services.api.messaging import notification_configuration as config
    from tools.initialize_database import transaction_body

    config.require_admin(c, administrator_id)
    for feature in features:
        c.execute(transaction_body(REGISTRATION_FILES[feature]), prepare=False)
        for definition in CATEGORIES[feature].definitions():
            config.verify_contract(c, definition.producer_code)


def main(*, legacy=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--administrator-id", type=int, required=True)
    parser.add_argument("--operational-owner")
    parser.add_argument(
        "--register-only", action="store_true", help="Keep all activation settings."
    )
    parser.add_argument(
        "--feature",
        action="append",
        choices=list(CATEGORIES),
        help="Repeat to select categories. Standard templates exist for "
        + ", ".join(ACTIVATABLE)
        + ".",
    )
    args = parser.parse_args()
    features = list(dict.fromkeys(args.feature or (["hold"] if legacy else [])))
    owner = (args.operational_owner or "").strip()
    if args.register_only:
        if args.operational_owner is not None:
            parser.error("Omit --operational-owner for registration alone.")
    else:
        if not features:
            parser.error(
                "Select --register-only or specify at least one --feature to activate."
            )
        if any(key not in ACTIVATABLE for key in features):
            parser.error(
                "A selected category has no standard bilingual templates. Use --register-only."
            )
        if not 1 <= len(owner) <= 200:
            parser.error(
                "Specify --operational-owner with 1 to 200 characters for activation."
            )

    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    from backend.services.api.database import open_pool, close_pool
    from backend.services.api.messaging.notification_registry import initialize_registry
    from backend.services.api.messaging.transactions import run

    initialize_registry()
    categories = (
        features if legacy or (args.register_only and features) else list(CATEGORIES)
    )

    def install(c):
        register(c, args.administrator_id, categories)
        installed = []
        if not args.register_only:
            for key in features:
                installed.extend(configure(c, args.administrator_id, owner, key))
        return installed

    open_pool()
    try:
        installed = run(args.administrator_id, install)
        print("Registered categories: " + ", ".join(categories))
        if not args.register_only:
            print(
                "Configured: "
                + (", ".join(installed) or "none. Existing configurations preserved.")
            )
    finally:
        close_pool()


if __name__ == "__main__":
    main()
