"""Convert Advanced Search dates between the editor and the API."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Literal

from .i18n_catalogue import render_message
from .locale_services import (
    LocalizedTimezoneError, current_locale_context, utc_instant_to_working, working_datetime_to_utc,
)


MAX_DATE_VALUES = 100


class SearchDateError(ValueError):
    """Identify the value that the user must correct."""

    def __init__(self, message: str, *, ambiguous: bool = False):
        super().__init__(message)
        self.ambiguous = ambiguous


def search_instant(value: str, occurrence: Literal["earlier", "later"] | None = None) -> str:
    """Resolve local input once. An explicit offset identifies the instant."""
    try:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ][0-9]{2}:[0-9]{2}"
            r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:[Zz]|[+-][0-9]{2}:[0-5][0-9])?", value
        ):
            raise ValueError
        moment = datetime.fromisoformat(value.upper())
        if moment.tzinfo is None:
            moment = working_datetime_to_utc(moment, current_locale_context()[1], occurrence)
        return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except LocalizedTimezoneError as error:
        raise SearchDateError(
            render_message(error.message_key, **error.parameters),
            ambiguous=error.message_key == "timezone.validation.wall_time.ambiguous",
        ) from None
    except (ValueError, OverflowError):
        raise SearchDateError(render_message("advanced_search.validation.datetime", example="2025-01-31 14:30")) from None


def search_date_input(value: str, *, include_offset: bool = False) -> str:
    """Keep the offset in lists so two occurrences can have the same local time."""
    if not value:
        return ""
    try:
        instant = datetime.fromisoformat(value.upper())
        if instant.tzinfo is None:
            return value
        local = utc_instant_to_working(instant, current_locale_context()[1])
    except (ValueError, OverflowError):
        # Keep incomplete input when the user changes another condition.
        return value
    if include_offset:
        return local.isoformat()
    local = local.replace(tzinfo=None)
    # Native controls accept milliseconds. The query keeps the complete instant.
    if local.microsecond:
        return local.isoformat(timespec="milliseconds")
    return local.isoformat(timespec="seconds" if local.second else "minutes")


def search_date_value(operator: str, value: str | list[str]) -> str | list[str]:
    if operator == "between":
        if not isinstance(value, list) or len(value) != 2 or not all(value):
            raise SearchDateError(render_message("advanced_search.validation.value_required"))
        start, end = map(search_instant, value)
        if datetime.fromisoformat(start) > datetime.fromisoformat(end):
            raise SearchDateError(render_message("advanced_search.validation.datetime_range"))
        return [start, end]
    if operator in {"in", "not_in"}:
        if not isinstance(value, list) or not 1 <= len(value) <= MAX_DATE_VALUES:
            raise SearchDateError(render_message("advanced_search.validation.datetime_list"))
        return [search_instant(item) for item in value]
    return search_instant(value)
