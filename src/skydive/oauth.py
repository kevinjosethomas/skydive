"""Browser sign-in with the public OAuth client ID of the open-source Codex CLI."""
import asyncio
from base64 import urlsafe_b64encode
from hashlib import sha256
import secrets
from urllib.parse import urlencode
import webbrowser

import aiohttp
from aiohttp import web

ISSUER = "https://auth.openai.com"
CALLBACK = "http://127.0.0.1:1455/auth/callback"
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"


def _open_browser(url):
    print(f"Sign in within 3 minutes\n{url}", flush=True)
    try:
        if webbrowser.open(url):
            return
    except (webbrowser.Error, OSError):
        pass
    print("Open the link above. For SSH, forward port 1455 with "
          "-L 127.0.0.1:1455:127.0.0.1:1455.", flush=True)


async def authorize():
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = asyncio.get_running_loop().create_future()

    async def callback(request):
        query = request.query
        if (request.host != "127.0.0.1:1455" or result.done()
                or query.getall("state", []) != [state]):
            raise web.HTTPBadRequest()
        code = query.get("code") if "error" not in query else None
        result.set_result(code)
        return web.Response(text="Return to the terminal to check your login.",
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    app = web.Application()
    app.router.add_get("/auth/callback", callback, allow_head=False)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 1455).start()
        query = urlencode(dict(client_id=CLIENT_ID, response_type="code", redirect_uri=CALLBACK,
                               scope="openid profile email", state=state,
                               code_challenge_method="S256", code_challenge=challenge))
        print("The browser will name Codex. This unofficial Skydive client uses its public "
              "client ID and saves the access token locally.", flush=True)
        await asyncio.to_thread(_open_browser, f"{ISSUER}/oauth/authorize?{query}")
        try:
            code = await asyncio.wait_for(result, 180)
        except TimeoutError:
            raise RuntimeError("Sign-in timed out. Run openai-skydive login again.") from None
        if not code:
            raise RuntimeError("Sign-in declined.")
    finally:
        await runner.cleanup()

    data = dict(client_id=CLIENT_ID, grant_type="authorization_code", code=code,
                redirect_uri=CALLBACK, code_verifier=verifier)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        async with http.post(f"{ISSUER}/oauth/token", data=data, allow_redirects=False) as response:
            if response.status != 200:
                raise RuntimeError(f"OpenAI rejected the exchange (HTTP {response.status}).")
            payload = await response.json()
            token = payload.get("access_token") if isinstance(payload, dict) else None
            if not isinstance(token, str) or not token:
                raise RuntimeError("OpenAI returned no access token.")
            return token
