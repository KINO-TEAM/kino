"""FIELD-02 local automated task timings, never observations of people."""

from time import perf_counter

from playwright.sync_api import sync_playwright

from fixtures.closing.field import compare, missing_checks, pairs


def report(name, started, inputs, observed, expected):
    elapsed = round((perf_counter() - started) * 1000)
    missing = expected.keys() - observed.keys()
    wrong = sum(observed[key] != expected.get(key) for key in observed)
    print(name, "ms", elapsed, "amount inputs", inputs, "missing", len(missing), "wrong", wrong)
    assert observed == expected


def main():
    sample = pairs()
    result = compare(sample)
    expected = {row.common_key: row.delta for row in result.differences}
    print("unverified checklist rows", missing_checks())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.set_default_timeout(6000)
        # Scripted transcription into a blank worksheet. No saved data, no human timing.
        page.set_content(
            "<table>"
            + "".join(
                f"<tr><th>{a.verified_key}</th><td>{a.total}</td><td>{b.total}</td><td><input></td></tr>"
                for a, b in sample
            )
            + "</table>"
        )
        observed = {}
        started = perf_counter()
        for row in page.locator("tr").all():
            key = row.locator("th").inner_text()
            a, b = map(int, row.locator("td").all_inner_texts()[:2])
            cell = row.locator("input")
            cell.fill(str(b - a))
            observed[key] = int(cell.input_value())
        report("worksheet", started, len(observed), observed, expected)

        page.goto("http://127.0.0.1:5291")
        page.get_by_text("매출·마감", exact=True).first.click()
        page.get_by_text("마감 비교 연습", exact=True).click()
        dialog = page.get_by_role("dialog", name="마감 비교 연습")
        start = dialog.get_by_text("합성 주문 비교", exact=True)
        start.wait_for()
        started = perf_counter()
        start.click()
        dialog.get_by_text("불일치 주문 2건", exact=True).click()
        observed = {}
        for row in dialog.locator("details .closing-line").all():
            key = row.locator("span").inner_text().splitlines()[0]
            observed[key] = int(row.locator("b").inner_text().removesuffix("원").replace(",", ""))
        report("preview", started, 0, observed, expected)
        dialog.get_by_text("합계 직접 입력").click()
        dialog.get_by_label("POS 장부", exact=True).fill("24900")
        dialog.get_by_label("비교 자료", exact=True).fill("25300")
        dialog.get_by_text("합계 비교", exact=True).click()
        dialog.get_by_text("+400원", exact=True).wait_for()
        assert not dialog.locator("details").count()
        dialog.get_by_label("마감 비교 닫기").click()
        dialog.wait_for(state="hidden")
        page.get_by_text("매출·마감", exact=True).first.click()
        page.get_by_text("마감 비교 연습", exact=True).wait_for()
        browser.close()


if __name__ == "__main__":
    main()
