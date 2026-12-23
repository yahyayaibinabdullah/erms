"""Install approved notification templates during deployment."""

import json

from .notification_catalogue import ACTIVATABLE, CATEGORIES, SEEDS


def configure(c, administrator_id, operational_owner, feature="hold"):
    """Publish the standard templates only for types without a saved version."""
    from . import notification_configuration as config
    from ..audit_context import event_source_context

    config.require_admin(c, administrator_id)
    if feature not in ACTIVATABLE:
        raise ValueError("No standard English and Arabic templates for this category.")
    definitions = CATEGORIES[feature].definitions()
    templates = json.loads(
        (SEEDS / f"{feature}-notification-templates.json").read_text(encoding="utf-8")
    )
    if set(templates) != {item.producer_code for item in definitions} or any(
        set(pair) != {"en", "ar"} for pair in templates.values()
    ):
        raise ValueError(f"Check the English and Arabic templates for {feature}.")
    source = event_source_context.set("seeding")
    installed = []
    try:
        for definition in definitions:
            _, producer = config.verify_contract(c, definition.producer_code)
            if producer["active_configuration_version_id"]:
                continue
            state = config.state(c, definition.producer_code)
            # Keep administrator drafts and disabled versions.
            if state["latest_version"]:
                continue
            payload = config.Configuration(
                expected_version=0,
                enabled=True,
                audience_mode=next(iter(definition.audience_resolvers)),
                operational_owner=operational_owner,
                templates=[
                    config.Template(
                        language_tag=tag,
                        subject_template=text[0],
                        body_template_rich_text=text[1],
                        review_status="published",
                    )
                    for tag, text in templates[definition.producer_code].items()
                ],
            )
            reason = f"Install approved {feature} notification templates"
            version = config.save(
                c, administrator_id, definition.producer_code, payload, reason
            )
            config.activate(
                c,
                administrator_id,
                definition.producer_code,
                version["id"],
                config.Expected(expected_version=version["version"]),
                reason,
            )
            installed.append(definition.producer_code)
    finally:
        event_source_context.reset(source)
    return installed
