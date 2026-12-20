"""NeoRé Web – reverse proxy for the Teco SoftPLC web interface of a NeoRé heat pump.

Modern browsers no longer run XSLT, so the controller's pages (XML + XSL stylesheet)
are transformed to HTML here. Everything else (live value polling, writes, scripts,
styles, CSV logs) is passed through unchanged. The proxy logs in to the controller
itself, so the browser never needs the controller password.
"""
import asyncio
import hashlib
import json
import logging
import os
import re
from urllib.parse import urljoin

from aiohttp import ClientSession, ClientTimeout, CookieJar, web
from lxml import etree

OPTIONS_FILE = os.environ.get("NEORE_OPTIONS", "/data/options.json")
PORT = int(os.environ.get("NEORE_PORT", "8099"))
# Requests from Home Assistant Ingress come from the Supervisor only
ALLOWED_PEERS = {"172.30.32.2", "127.0.0.1", "::1"}

log = logging.getLogger("neore_web")

STYLESHEET_PI = re.compile(rb'<\?xml-stylesheet[^>]*href="([^"]+)"', re.I)
LOGIN_ROOT = re.compile(rb"<LOGIN[\s>]")
ACER = re.compile(rb'<ACER\s+VALUE="(\d+)"')
# Request headers worth forwarding to the controller
FORWARD_REQ = ("content-type", "x-tecomat", "accept", "accept-language")
# Response headers worth returning to the browser (never Set-Cookie)
FORWARD_RESP = ("content-type", "cache-control", "content-disposition", "last-modified")


def load_options():
    with open(OPTIONS_FILE, encoding="utf-8") as f:
        o = json.load(f)
    return {
        "host": (o.get("host") or "").strip(),
        "user": o.get("user", "neore"),
        "password": o.get("password", ""),
        "start_page": (o.get("start_page") or "PAGE58.XML").lstrip("/"),
        "allow_any_client": bool(o.get("allow_any_client", False)),
        "log_level": o.get("log_level", "info"),
    }


class Plc:
    def __init__(self, host, user, password):
        self.base = f"http://{host}/"
        self.user = user
        self.password = password
        self.session = None
        self.login_lock = asyncio.Lock()
        self.xsl_cache = {}

    async def start(self):
        # unsafe=True: the controller is addressed by IP and aiohttp ignores IP cookies otherwise
        self.session = ClientSession(
            cookie_jar=CookieJar(unsafe=True),
            timeout=ClientTimeout(total=30),
            auto_decompress=True,
        )

    async def close(self):
        if self.session:
            await self.session.close()

    def _sid(self):
        for c in self.session.cookie_jar:
            if c.key == "SoftPLC":
                return c.value
        return None

    async def login(self):
        """GET LOGIN.XML for a session number, then POST sha1(session + password)."""
        async with self.login_lock:
            self.session.cookie_jar.clear()
            async with self.session.get(self.base + "LOGIN.XML") as r:
                await r.read()
            sid = self._sid()
            if not sid:
                raise RuntimeError("Controller did not send the SoftPLC session cookie")
            digest = hashlib.sha1((sid + self.password).encode("latin-1")).hexdigest()
            async with self.session.post(
                self.base + "LOGIN.XML",
                data={"USER": self.user, "PASS": digest},
                allow_redirects=False,
            ) as r:
                body = await r.read()
            m = ACER.search(body)
            if m and m.group(1) != b"0":
                raise RuntimeError(f"Controller login failed (ACER={m.group(1).decode()}): check user and password")
            log.info("Logged in to the controller (session %s)", sid)

    @staticmethod
    def _needs_login(status, headers, body):
        if status in (401, 403):
            return True
        loc = headers.get("Location", "")
        if status in (301, 302, 303, 307) and "login.xml" in loc.lower():
            return True
        return bool(LOGIN_ROOT.search(body[:400]))

    async def request(self, method, path, query, headers, data):
        url = self.base + path + (("?" + query) if query else "")
        for attempt in (1, 2):
            if attempt == 1 and not self._sid():
                await self.login()
            async with self.session.request(
                method, url, headers=headers, data=data, allow_redirects=False
            ) as r:
                body = await r.read()
                status, rh = r.status, r.headers
            if attempt == 1 and self._needs_login(status, rh, body):
                log.info("Session expired, logging in again")
                await self.login()
                continue
            return status, rh, body
        return status, rh, body

    async def stylesheet(self, page_path, href):
        url = urljoin(self.base + page_path, href)
        xslt = self.xsl_cache.get(url)
        if xslt is None:
            rel = url[len(self.base):] if url.startswith(self.base) else url
            path, _, query = rel.partition("?")
            status, _, body = await self.request("GET", path, query, {}, None)
            if status != 200:
                raise RuntimeError(f"Stylesheet {href} returned HTTP {status}")
            xslt = etree.XSLT(etree.fromstring(body))
            if len(self.xsl_cache) > 200:
                self.xsl_cache.clear()
            self.xsl_cache[url] = xslt
        return xslt


def wants_page(request):
    """True for a browser navigation (page, frame), False for XHR polling and writes."""
    h = request.headers
    if "x-tecomat" in h:
        return False
    dest = h.get("Sec-Fetch-Dest", "").lower()
    if dest:
        return dest in ("document", "iframe", "frame")
    return "text/html" in h.get("Accept", "")


async def transform(plc, path, body):
    m = STYLESHEET_PI.search(body[:600])
    if not m:
        return None
    xslt = await plc.stylesheet(path, m.group(1).decode("latin-1"))
    result = xslt(etree.fromstring(body))
    return str(result).encode("utf-8")


def make_app(opts):
    plc = Plc(opts["host"], opts["user"], opts["password"])

    @web.middleware
    async def only_ingress(request, handler):
        if not opts["allow_any_client"] and request.remote not in ALLOWED_PEERS:
            raise web.HTTPForbidden(text="Only Home Assistant Ingress may connect")
        return await handler(request)

    async def handle(request):
        path = request.match_info.get("path", "")
        upper = path.upper()
        # Open the main page directly: INDEX.XML is the language selection, and picking a
        # language there writes the language register to the controller every time
        if path == "":
            raise web.HTTPFound(opts["start_page"])
        # The proxy handles authentication; the controller's own login page is not needed
        if upper == "LOGIN.XML":
            raise web.HTTPFound(opts["start_page"])
        headers = {k: v for k, v in request.headers.items() if k.lower() in FORWARD_REQ}
        data = await request.read() if request.can_read_body else None
        try:
            status, rh, body = await plc.request(request.method, path, request.query_string, headers, data)
        except Exception as e:  # noqa: BLE001
            log.error("Controller request %s %s failed: %s", request.method, path, e)
            return web.Response(status=502, text=f"NeoRé controller not reachable: {e}")

        if status in (301, 302, 303, 307):
            loc = rh.get("Location", "")
            if loc.startswith(plc.base):
                loc = loc[len(plc.base):]
            loc = loc.lstrip("/") or opts["start_page"]
            if "login.xml" in loc.lower():
                loc = opts["start_page"]
            raise web.HTTPFound(loc)

        if status == 200 and request.method == "GET" and wants_page(request):
            try:
                html = await transform(plc, path, body)
            except Exception as e:  # noqa: BLE001
                log.error("XSLT of %s failed: %s", path, e)
                html = None
            if html is not None:
                return web.Response(
                    body=html,
                    headers={"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"},
                )

        out = {k: v for k, v in rh.items() if k.lower() in FORWARD_RESP}
        return web.Response(status=status, body=body, headers=out)

    async def on_startup(app):
        await plc.start()
        try:
            await plc.login()
        except Exception as e:  # noqa: BLE001
            log.error("Initial login failed: %s (will retry on first request)", e)

    async def on_cleanup(app):
        await plc.close()

    app = web.Application(middlewares=[only_ingress], client_max_size=16 * 1024 * 1024)
    app.router.add_route("*", "/{path:.*}", handle)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main():
    opts = load_options()
    logging.basicConfig(
        level=getattr(logging, opts["log_level"].upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if not opts["host"]:
        log.error("Set the controller address (host) in the add-on options")
        raise SystemExit(1)
    if not opts["password"]:
        log.warning("No controller password set in the add-on options")
    log.info("NeoRé Web proxy for %s on port %d", opts["host"], PORT)
    web.run_app(make_app(opts), port=PORT, access_log=None, print=None)


if __name__ == "__main__":
    main()
