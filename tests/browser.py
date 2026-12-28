"""Run directly with Playwright and Chrome against an explicitly chosen gateway."""

import sys

from playwright.sync_api import expect, sync_playwright


def smoke(base):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        errors = []
        for width in (1440, 390):
            page = browser.new_page(viewport={"width": width, "height": 920})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base)
            expect(page.locator("#run")).to_be_enabled()
            assert page.evaluate("document.body.scrollWidth") <= width
            if width == 390:
                page.locator("#path").select_option("/api/v1/summarize")
                page.locator("#summary").fill("Agents use APIs. APIs require payments.")
            else:
                page.locator(".route").last.click()
            page.locator("#run").click()
            expect(page.locator("#state")).to_contain_text("200 OK", timeout=60000)
            expect(page.locator(".steps li.done")).to_have_count(5)
            page.locator(".steps button").nth(1).click()
            assert "X-Payment-Required" in page.locator("#result").inner_text()
            assert "token" not in page.locator("#result").inner_text()
            page.locator(".steps button").nth(4).click()
            assert '"receipt"' in page.locator("#result").inner_text()
            page.locator("#close").click()
            page.locator("#filter").select_option("XLM")
            expect(page.locator("#rows")).to_contain_text("XLM")
            print(
                width,
                page.locator("#prooflink").get_attribute("href") or "demo",
                flush=True,
            )
            page.close()
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    smoke(sys.argv[1])
