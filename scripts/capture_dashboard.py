"""Capture and verify the local dashboard against the seeded API."""

import argparse
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/screenshots"))
    parser.add_argument(
        "--browser-channel",
        default="chrome",
        help="Use an installed Chromium channel, or 'bundled' for Playwright Chromium.",
    )
    args = parser.parse_args()
    api = "http://127.0.0.1:8000"
    ui = "http://127.0.0.1:8501"
    with httpx.Client(base_url=api, timeout=10) as client:
        health = client.get("/health")
        health.raise_for_status()
        if health.json()["provider"] != "mock":
            raise SystemExit("Use the offline mock provider for reproducible screenshots.")
        blocked = client.post("/validate", json={"sql": "SELECT pg_backend_pid()"})
        blocked.raise_for_status()
        assert blocked.json()["approved"] is False

    args.output.mkdir(exist_ok=True, parents=True)
    expect.set_options(timeout=25000)
    with sync_playwright() as playwright:
        channel = None if args.browser_channel == "bundled" else args.browser_channel
        browser = playwright.chromium.launch(channel=channel, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1450})
        page.set_default_timeout(20000)
        page.goto(ui)
        expect(page.get_by_role("heading", name="Ask Your Database", exact=True)).to_be_visible()
        page.get_by_role("button", name="Compare monthly sales during the last quarter?").click()
        page.get_by_role("button", name="Generate SQL", exact=True).click()
        expect(page.get_by_text("Approved for read-only execution.")).to_be_visible()
        page.get_by_role("button", name="Run approved query").click()
        expect(page.get_by_role("heading", name="Query results")).to_be_visible()
        expect(page.locator(".plotly .scatterlayer")).to_be_visible()
        page.get_by_role(
            "heading", name="Ask Your Database", exact=True
        ).scroll_into_view_if_needed()
        page.screenshot(path=args.output / "ask-database.png", animations="disabled")
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Download results CSV").click()
        assert download_info.value.suggested_filename == "queryguard-results.csv"

        for name, required, filename, height in (
            ("Database Explorer", "Synthetic sample", "database-explorer.png", 940),
            ("Query History", "Audit records", "query-history.png", 980),
            ("Benchmarks", "Correctness by difficulty", "evaluation.png", 1040),
        ):
            page.set_viewport_size({"width": 1440, "height": height})
            page.get_by_role("link", name=name).click()
            expect(page.get_by_role("heading", name=required, exact=True)).to_be_visible()
            if filename == "query-history.png":
                expect(page.get_by_text("Rejection reasons", exact=True)).to_be_visible()
            if filename == "evaluation.png":
                expect(page.locator(".plotly .barlayer")).to_be_visible()
            page.screenshot(path=args.output / filename, animations="disabled")
        browser.close()
    print(f"Captured four verified dashboard pages in {args.output}.")


if __name__ == "__main__":
    main()
