"""Page capture: a real documentation page → a tall screenshot of its main content + a map of its text blocks.

POST /capture {url, selector?, max_height?}
  → {ok, title, url, width, height, jpg_b64, blocks: [{t, tag, x, y, w, h}], status}

Runs as its own service (same image as the motion renderer) on a network WITH internet, unlike the renderer.
Only allow-listed documentation hosts can be opened, and every request the page makes to any other host
(analytics, ads, fonts elsewhere) is aborted. No scene code ever runs here: only a fixed capture script.
"""

import base64
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

# hosts a capture may open, and hosts the opened page may load assets from (suffix match)
ALLOW = tuple(h.strip().lower() for h in os.environ.get(
    "CAPTURE_HOSTS", "docs.aws.amazon.com,aws.amazon.com,awsstatic.com,amazonaws.com").split(",") if h.strip())  # fmt: skip
WIDTH = 1180  # CSS px of the content column (docs read well at this width)
SCALE = 2.5  # device pixels per CSS px: sharp when a narrow doc column is shown large on a 4K frame
MAX_H = 6000  # CSS px kept (a long page is cut, the map says so); 6000 × 2.5 stays under Chrome's 16384 px

HIDE = """
[id^="awsccc"], #awsdocs-cookie-consent-container, .awsui-modal, [class*="cookie"], [id*="cookie"],
#awsdocs-header, #left-column, #right-column, .feedback-widget, #awsdocs-footer, footer,
[class*="banner"], [role="banner"], [role="navigation"], #main-col-footer, .awsdocs-page-utilities,
.awsdocs-thumb-feedback, #awsdocs-language-selector { display: none !important; }
html, body { background: #ffffff !important; }
"""

# floating menus would be painted over the content in a full-page shot: fixed ones go, sticky ones stay in flow
UNSTICK_JS = r"""() => { for (const el of document.querySelectorAll('body *')) {
  const p = getComputedStyle(el).position;
  if (p === 'fixed') el.style.setProperty('display', 'none', 'important');
  else if (p === 'sticky') el.style.setProperty('position', 'relative', 'important');
} }"""

MAP_JS = r"""(sel) => {
  const root = (sel && document.querySelector(sel)) || document.querySelector('#main-col-body')
    || document.querySelector('main') || document.querySelector('[role=main]') || document.body;
  root.style.maxWidth = 'none';
  root.setAttribute('data-mh-capture', '1');
  const r0 = root.getBoundingClientRect();
  const tags = 'h1,h2,h3,h4,p,li,td,th,dt,dd,pre,code,figcaption,caption,a,b,strong,span.title,div.title';
  const out = [];
  for (const el of root.querySelectorAll(tags)) {
    const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 600) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    // only text that is fully visible: not past the column's edges, not scrolled away inside a tab strip
    // or a table box that scrolls on its own (its hidden rows would map onto the text drawn below it)
    if (r.left < r0.left - 1 || r.right > r0.right + 1) continue;
    let clipped = false;
    for (let a = el.parentElement; a && a !== root; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue;
      const ra = a.getBoundingClientRect();
      if (r.left < ra.left - 1 || r.right > ra.right + 1 || r.top < ra.top - 1 || r.bottom > ra.bottom + 1) {
        clipped = true; break;
      }
    }
    if (clipped) continue;
    out.push({t, tag: el.tagName.toLowerCase(), x: Math.round(r.left - r0.left), y: Math.round(r.top - r0.top),
              w: Math.round(r.width), h: Math.round(r.height)});
  }
  return {x: r0.left + window.scrollX, y: r0.top + window.scrollY, w: r0.width, h: r0.height,
          title: document.title, blocks: out};
}"""


def _allowed(host: str) -> bool:
    host = (host or "").lower()
    return any(host == a or host.endswith("." + a) for a in ALLOW)


def capture(req: dict) -> dict:
    url = str(req.get("url", ""))
    u = urlparse(url)
    if u.scheme != "https" or not _allowed(u.hostname or ""):
        return {"ok": False, "error": f"host not allowed: {u.hostname}"}
    max_h = min(int(req.get("max_height") or MAX_H), MAX_H)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-dev-shm-usage", "--disable-gpu"], chromium_sandbox=False)
        try:
            ctx = browser.new_context(viewport={"width": WIDTH + 80, "height": 1000}, device_scale_factor=SCALE,
                                      java_script_enabled=True, locale="en-US", accept_downloads=False)  # fmt: skip
            ctx.route("**/*", lambda r: r.continue_() if _allowed(urlparse(r.request.url).hostname or "")
                      and r.request.resource_type not in ("media", "websocket") else r.abort())  # fmt: skip
            page = ctx.new_page()
            resp = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            status = resp.status if resp else 0
            if status >= 400:
                return {"ok": False, "error": f"HTTP {status}", "status": status}
            try:
                page.wait_for_load_state("networkidle", timeout=15_000)
            except Exception:  # noqa: BLE001 — some pages never go idle; the content is there
                pass
            page.add_style_tag(content=HIDE)
            # scroll through once so lazy content (price tables, images) loads, then back to the top
            for _ in range(30):
                if page.evaluate("window.scrollBy(0, 900); window.scrollY + innerHeight >= document.body.scrollHeight"):
                    break
                page.wait_for_timeout(250)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(800)
            page.evaluate(UNSTICK_JS)
            page.evaluate("document.fonts.ready")
            m = page.evaluate(MAP_JS, req.get("selector") or None)
            used = max((b["y"] + b["h"] for b in m["blocks"]), default=m["h"]) + 40  # no blank tail
            full = min(m["h"], used)
            h = int(min(full, max_h))
            if m["w"] < 200 or h < 100:
                return {"ok": False, "error": "no readable content on the page", "status": status}
            # the element itself (Playwright scrolls it into place; page coordinates are wrong on app-style
            # layouts that scroll an inner container), cut to h by clipping the element
            page.evaluate("(h) => { const r = document.querySelector('[data-mh-capture]');"
                          " r.style.maxHeight = h + 'px'; r.style.overflow = 'hidden'; }", h)  # fmt: skip
            jpg = page.locator("[data-mh-capture]").screenshot(type="jpeg", quality=82, timeout=60_000)
            blocks = [b for b in m["blocks"] if b["y"] + b["h"] <= h]
            return {"ok": True, "status": status, "url": page.url, "title": m["title"], "width": round(m["w"]),
                    "height": h, "scale": SCALE, "cut": full > h + 1, "jpg_b64": base64.b64encode(jpg).decode(),
                    "blocks": blocks}  # fmt: skip
        finally:
            browser.close()


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        self._json(200 if self.path == "/health" else 404, {"status": "ok"} if self.path == "/health" else {})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/capture":
            return self._json(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length", 0))
        if n > 10_000:
            return self._json(413, {"error": "request too large"})
        try:
            req = json.loads(self.rfile.read(n))
            self._json(200, capture(req))
        except Exception as e:  # noqa: BLE001
            self._json(200, {"ok": False, "error": f"{type(e).__name__}: {e}"[:1000]})

    def log_message(self, fmt: str, *args) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8010), Handler).serve_forever()  # noqa: S104
