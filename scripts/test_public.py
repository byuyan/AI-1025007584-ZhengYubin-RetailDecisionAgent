"""真实公网验证在线入口。"""
from playwright.sync_api import sync_playwright

URL = "https://4m1vc32qwspfs.doubao.link/app/app_17mrprtnnzp"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    page = b.new_page(viewport={"width": 1440, "height": 900})
    fails = []
    page.on("response", lambda r: fails.append((r.status, r.url)) if r.status >= 400 and "api/" not in r.url else None)
    page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    print("final page url:", page.url)
    try:
        page.wait_for_function("document.getElementById('engineBadge').textContent.includes('在线智能体已就绪')", timeout=150000)
        print("PUBLIC PYODIDE READY OK")
    except Exception as e:
        print("BADGE:", page.locator("#engineBadge").inner_text())
        print("Thinking text:", page.locator("#thinkingText").inner_text() if page.locator("#thinkingText") else "")
        print("HTTP >=400 responses:", fails[:15])
        page.screenshot(path=r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent\docs\screenshots\public_debug.png")
        raise
    page.fill("#inputBox", "上季度华东区哪类产品毛利下滑最快？")
    page.click("#sendBtn")
    page.wait_for_selector(".msg.agent .bubble", timeout=45000)
    page.wait_for_timeout(1200)
    print("PUBLIC ANSWER:", page.locator(".msg.agent").last.inner_text()[:260].replace("\n", " "))
    page.screenshot(path=r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent\docs\screenshots\public_test_ok.png")
    b.close()
