"""Isolate the language and the NiceGUI client for each bilingual test."""
from contextvars import copy_context
import json
from pathlib import Path

import pytest
from nicegui import Client, ui

from frontend.webui.i18n_catalogue import clear_active_messages, set_active_messages
from frontend.webui.locale_services import clear_locale_context, set_locale_context


@pytest.fixture(scope="session")
def arabic_messages():
    path = Path(__file__).parents[1] / "i18n/messages.ar.generated.json"
    return {row["message_key"]: row["translated_text"] for row in json.loads(path.read_text())["items"]}


@pytest.fixture(params=["en", "ar"])
def bilingual_client(request, arabic_messages):
    client = Client(ui.page("/bilingual-controls"), request=None)

    def configure():
        with client:
            set_locale_context(request.param, "Asia/Dubai")
            set_active_messages(arabic_messages if request.param == "ar" else {})

    try:
        # Keep the client settings separate from the default test context.
        copy_context().run(configure)
        yield client, request.param
    finally:
        clear_active_messages(client.id)
        clear_locale_context(client.id)
        client.delete()
