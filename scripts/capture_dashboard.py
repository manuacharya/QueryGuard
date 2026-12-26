"""Capture and verify the local dashboard against the seeded API."""

import argparse
import re
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/screenshots"))
    parser.add_argument("--provider", choices=("mock", "gemini"), default="mock")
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
        if health.json()["provider"] != args.provider:
            raise SystemExit(f"Start the local API with QUERYGUARD_PROVIDER={args.provider}.")
        if args.provider == "mock":
            blocked = client.post("/validate", json={"sql": "SELECT pg_backend_pid()"})
            blocked.raise_for_status()
            assert blocked.json()["approved"] is False

    args.output.mkdir(exist_ok=True, parents=True)
    expect.set_options(timeout=25000)
    with sync_playwright() as playwright:
        channel = None if args.browser_channel == "bundled" else args.browser_channel
        browser = playwright.chromium.launch(channel=channel, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1560})
        page.set_default_timeout(20000)
        page.goto(ui)
        expect(page.get_by_role("heading", name="Ask Your Database", exact=True)).to_be_visible()
        if args.provider == "gemini":
            question = page.get_by_role("textbox", name="Business question")
            question.fill("Give monthly completed order counts in 2025, earliest month first.")
            question.press("Tab")
        else:
            page.get_by_role(
                "button", name="Compare monthly sales during the last quarter?"
            ).click()
        page.get_by_role("button", name="Generate SQL", exact=True).click()
        expect(page.get_by_text("Approved for read-only execution.")).to_be_visible()
        if args.provider == "gemini":
            expect(page.get_by_text("Gemini ·", exact=False).first).to_be_visible()
        page.get_by_role("button", name="Run approved query").click()
        expect(page.get_by_role("heading", name="Query results")).to_be_visible()
        expect(page.locator(".plotly .scatterlayer, .plotly .barlayer")).to_be_visible()
        page.get_by_role(
            "heading", name="Ask Your Database", exact=True
        ).scroll_into_view_if_needed()
        suffix = "-gemini" if args.provider == "gemini" else ""
        page.screenshot(path=args.output / f"ask-database{suffix}.png", animations="disabled")
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Download results CSV").click()
        assert download_info.value.suggested_filename == "queryguard-results.csv"

        pages = [("Benchmarks", "Correctness by difficulty", f"evaluation{suffix}.png", 1080)]
        if args.provider == "mock":
            pages[:0] = [
                ("Database Explorer", "Synthetic sample", "database-explorer.png", 940),
                ("Query History", "Audit records", "query-history.png", 980),
            ]
        for name, required, filename, height in pages:
            page.set_viewport_size({"width": 1440, "height": height})
            page.get_by_role("link", name=name).click()
            expect(page.get_by_role("heading", name=required, exact=True)).to_be_visible()
            if filename == "query-history.png":
                expect(page.get_by_text("Rejection reasons", exact=True)).to_be_visible()
            if name == "Benchmarks":
                if args.provider == "gemini":
                    page.get_by_role("combobox", name="Provider run").click()
                    page.get_by_role("option", name="Live Gemini", exact=True).click()
                    expect(
                        page.get_by_text(re.compile(r"^Model · (?:models/)?gemini-"))
                    ).to_be_visible()
                chart = page.locator(".plotly .barlayer")
                expect(chart).to_have_count(1)
                expect(chart).to_be_visible()
            page.screenshot(path=args.output / filename, animations="disabled")
        browser.close()
    print(f"Captured {len(pages) + 1} verified dashboard pages in {args.output}.")


if __name__ == "__main__":
    main()
