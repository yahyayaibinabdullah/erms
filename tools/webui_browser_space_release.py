"""Check the authenticated loading path and repeat visits to Spaces in both languages."""

from time import perf_counter
from urllib.parse import parse_qs, urlsplit


def check_release(page):
    api = "/api/v1/physical-spaces"
    with page.check("sign in and load the dashboard"):
        page.driver.execute_script("performance.setResourceTimingBufferSize(4096)")
        start = perf_counter()
        page.login()
        page.one(".dashboard-overview-primary")
        elapsed = perf_counter() - start
        resources = page.driver.execute_script(
            "return performance.getEntriesByType('resource').map(x => x.name)"
        )
        paths = [urlsplit(url).path for url in resources]
        assert paths and not [
            path
            for path in paths
            if any(
                token in path.lower()
                for token in (
                    "zxing",
                    "quagga",
                    "jsqr",
                    "barcode-detector",
                    "getusermedia",
                    "camera",
                )
            )
        ]
        assert not [e for e in page.events() if e["path"].startswith(api)]
        page.report["authenticated_load"] = {
            "seconds": elapsed,
            "resource_paths": paths,
        }

    def option(kind, query):
        result = page.api.get(f"{api}/setup-options/{kind}", params={"q": query})
        result.raise_for_status()
        return result.json()["items"][0]["id"]

    def add_site(code):
        result = page.api.post(
            api + "/sites",
            json=dict(
                hierarchy=dict(code="H" + code, name=code, levels=["site", "shelf"]),
                code=code,
                name="Archive " + code,
                creating_role_id=option("creating-roles", "ARCHIVE"),
                storage_order=1,
                security_level_id=option("security", ""),
                address="Archive Road",
                telephone="1234",
                contact_user_id=option("contacts", "admin@test.invalid"),
                box_usage="optional",
            ),
        )
        result.raise_for_status()

    for language in ("en", "ar"):
        if language == "ar":
            page.settings()
            page.language_change("ar")
        with page.check(
            "reopen the Spaces tree and read the current Sites in " + language
        ):
            samples = []
            for visit in range(3):
                code = f"RELEASE-{language.upper()}-{visit}"
                add_site(code)
                page.settings()
                button = page.one("button.erms-nav-link", page.t("spaces.ui.title"))
                first = len(page.events())
                start = perf_counter()
                page.activate(button)
                tree = page.one("[data-space-tree]")
                page.wait.until(lambda _: code in tree.text)
                samples.append(perf_counter() - start)
                reads = [
                    e
                    for e in page.events()[first:]
                    if e["path"] == api + "/nodes"
                    and "parent_id" not in parse_qs(e["query"])
                ]
                assert len(reads) == 1 and reads[0]["status"] == 200, reads
                page.drawer("dashboard")
                page.one(".dashboard-overview-primary")
            page.report.setdefault("space_visits", {})[language] = samples
            page.errors()
