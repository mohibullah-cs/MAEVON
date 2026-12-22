"""Optional browser end-to-end check (needs Playwright + Chromium). Run:  python tests/e2e_browser.py
Starts MAEVON against the local mock Groq server and drives the real UI."""
import os, subprocess, sys, tempfile, time, pathlib, urllib.request
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import mock_groq
from conftest import TXT_SAMPLE, make_pdf
from playwright.sync_api import sync_playwright, expect

srv, groq_url = mock_groq.start()
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "policies.txt").write_text(TXT_SAMPLE)
(tmp / "report.pdf").write_bytes(make_pdf(["Annual Report\nRevenue grew by twelve percent this year.", "Risks\nSupply chain disruption is the main risk."]))
(tmp / "bad.exe").write_bytes(b"MZ")
env = dict(os.environ, MAEVON_DATA_DIR=str(tmp / "data"), MAEVON_PORT="5088", GROQ_BASE_URL=groq_url, GROQ_API_KEY=mock_groq.VALID_KEY)
proc = subprocess.Popen([sys.executable, "-c", "from app import create_app; create_app().run(port=5088)"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(50):
    try: urllib.request.urlopen("http://127.0.0.1:5088/healthz"); break
    except Exception: time.sleep(0.2)
shots = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else tmp
results, errors = [], []
def step(name, fn):
    try: fn(); results.append(("PASS", name)); print("PASS", name, flush=True)
    except Exception as e: results.append(("FAIL", f"{name}: {str(e)[:300]}")); print("FAIL", name, str(e)[:200], flush=True)
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(str(e))); pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        U = "http://127.0.0.1:5088/#/"
        pg.goto(U + "dashboard"); pg.wait_for_timeout(500)
        step("dashboard shows empty state for new user", lambda: expect(pg.get_by_text("Upload your first document")).to_be_visible())
        step("AI pill shows connected", lambda: expect(pg.locator("#ai-pill-text")).to_contain_text("AI ready"))
        pg.goto(U + "library"); pg.wait_for_timeout(400)
        def upload():
            pg.set_input_files("input[type=file]", [str(tmp / "policies.txt"), str(tmp / "report.pdf"), str(tmp / "bad.exe")])
            expect(pg.locator(".doc")).to_have_count(2, timeout=8000)
            expect(pg.locator(".badge.ok", has_text="Ready")).to_have_count(2, timeout=8000)
        step("upload TXT+PDF via UI, both reach Ready", upload)
        step("unsupported file rejected with message", lambda: expect(pg.get_by_text("Unsupported type").first).to_be_visible())
        pg.screenshot(path=str(shots / "e2e-library.png"))
        def detail():
            pg.locator(".doc", has_text="report.pdf").click(); expect(pg.locator(".modal")).to_be_visible()
            expect(pg.locator(".modal")).to_contain_text("Pages2"); pg.keyboard.press("Escape")
        step("document detail modal (pages, status)", detail)
        pg.goto(U + "collections"); pg.wait_for_timeout(300)
        def collection():
            pg.get_by_role("button", name="Create your first collection").click(); pg.fill(".modal input", "HR"); pg.get_by_role("button", name="Save").click()
            expect(pg.locator(".crumb")).to_contain_text("HR"); pg.get_by_role("button", name="Add documents").click()
            pg.locator(".modal .check", has_text="policies.txt").click(); pg.get_by_role("button", name="Add selected").click()
            expect(pg.locator(".doc", has_text="policies.txt")).to_be_visible()
            pg.fill("input[aria-label='Search within collection']", "vacation days"); pg.keyboard.press("Enter")
            expect(pg.locator(".result", has_text="twenty-five")).to_be_visible()
        step("create collection, add doc, search within it", collection)
        pg.goto(U + "search"); pg.wait_for_timeout(300)
        def search():
            pg.fill("input[aria-label='Search query']", "how often must passwords change"); pg.keyboard.press("Enter")
            expect(pg.locator(".result", has_text="rotate their passwords")).to_be_visible(); expect(pg.locator("mark").first).to_be_visible()
            pg.screenshot(path=str(shots / "e2e-search.png"))
        step("semantic search shows highlighted result", search)
        step("no-result query shows empty state", lambda: (pg.fill("input[aria-label='Search query']", "quantum chromodynamics"), pg.keyboard.press("Enter"), expect(pg.get_by_text("No results found")).to_be_visible()))
        pg.goto(U + "assistant"); pg.wait_for_timeout(400)
        def chat():
            pg.fill("textarea", "How many vacation days do staff get?"); pg.keyboard.press("Enter")
            expect(pg.locator(".msg.ai .cite").first).to_be_visible(timeout=8000)
            expect(pg.locator(".msg.ai .b-meta")).to_contain_text("From your documents", timeout=8000)
            expect(pg.locator(".conv-item.on")).to_contain_text("How many vacation days")
            pg.screenshot(path=str(shots / "e2e-chat.png"))
        step("chat streams answer, citation chip, auto title, history entry", chat)
        step("[S99] invalid citation not shown", lambda: expect(pg.locator(".msg.ai .md")).not_to_contain_text("S99"))
        def cite():
            pg.locator(".msg.ai .cite").first.click(); expect(pg.locator(".src .ex").first).to_be_visible()
            expect(pg.locator(".src .ex").first).to_contain_text("twenty-five days")
        step("clicking citation reveals the real passage", cite)
        def rename():
            pg.locator(".chat-title").click(); pg.fill(".title-input", "Vacation policy"); pg.keyboard.press("Enter")
            expect(pg.locator(".conv-item.on")).to_contain_text("Vacation policy")
        step("rename conversation", rename)
        step("follow-up general question works", lambda: (pg.fill("textarea", "What is the capital of France?"), pg.keyboard.press("Enter"), expect(pg.get_by_text("General answer.")).to_be_visible(timeout=8000), expect(pg.get_by_text("General knowledge")).to_be_visible()))
        def reopen():
            pg.goto(U + "history"); pg.wait_for_timeout(300); pg.get_by_text("Vacation policy").click(); pg.wait_for_timeout(500)
            expect(pg.locator(".msg")).to_have_count(4); expect(pg.locator(".msg.ai .cite").first).to_be_visible()
        step("history: reopen saved conversation with order + sources", reopen)
        step("document question with no match never guesses", lambda: (pg.fill("textarea", "What does my document say about quantum chromodynamics?"), pg.keyboard.press("Enter"), expect(pg.get_by_text("couldn't find anything relevant")).to_be_visible(timeout=8000)))
        pg.goto(U + "research"); pg.wait_for_timeout(400)
        def research():
            pg.fill("textarea[aria-label='Research question']", "What is the vacation policy for staff?"); pg.get_by_role("button", name="Run research").click()
            expect(pg.get_by_text("Generated analysis")).to_be_visible(timeout=10000); expect(pg.get_by_text("Retrieved evidence")).to_be_visible()
            expect(pg.locator(".quote")).to_have_count(1); expect(pg.get_by_text("removed because it couldn't be verified")).to_be_visible()
            pg.screenshot(path=str(shots / "e2e-research.png"), full_page=False)
        step("research: analysis + evidence separated, fake quote removed", research)
        pg.goto(U + "sources"); pg.wait_for_timeout(500)
        step("sources page lists real retrievals with origin", lambda: (expect(pg.locator(".result").first).to_contain_text("policies.txt"), expect(pg.get_by_text("From conversation").first).to_be_visible()))
        pg.goto(U + "settings/ai"); pg.wait_for_timeout(300)
        step("settings: test connection succeeds", lambda: (pg.get_by_role("button", name="Test connection").click(), expect(pg.get_by_text("Connected.")).to_be_visible(timeout=8000)))
        step("settings: key is masked", lambda: expect(pg.locator("code.muted")).to_contain_text("gsk_••••"))
        def delete_doc():
            pg.goto(U + "library"); pg.wait_for_timeout(400); pg.locator(".doc", has_text="report.pdf").click()
            pg.get_by_role("button", name="Delete").click(); pg.locator(".modal").last.get_by_role("button", name="Delete").click()
            expect(pg.locator(".doc")).to_have_count(1, timeout=5000)
        step("delete document via UI", delete_doc)
        # mobile
        m = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True).new_page()
        m.on("pageerror", lambda e: errors.append("mobile: " + str(e)))
        def mobile():
            m.goto(U + "assistant"); m.wait_for_timeout(500); m.fill("textarea", "How many vacation days do staff get?"); m.locator(".send").tap()
            expect(m.locator(".msg.ai .cite").first).to_be_visible(timeout=8000)
            assert not m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"), "horizontal overflow"
            m.screenshot(path=str(shots / "e2e-mobile-chat.png"))
            m.locator("#more").tap(); expect(m.locator(".sidebar")).to_be_visible(); m.screenshot(path=str(shots / "e2e-mobile-menu.png"))
        step("mobile: chat works, no overflow, drawer menu opens", mobile)
        b.close()
finally:
    proc.terminate(); srv.shutdown()
for r in results: print(*r)
print("JS errors:", errors or "none")
sys.exit(1 if any(r[0] == "FAIL" for r in results) or errors else 0)
