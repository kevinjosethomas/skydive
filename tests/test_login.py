"""Offline tests with synthetic credentials. Never touch the real token file."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from skydive import Offer, login, signaler


class LoginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(login, "TOKEN_FILE", Path(directory) / "openai-skydive" / "token"))

    def test_login_logout(self):
        output = StringIO()
        with redirect_stdout(output), patch("sys.argv", ["openai-skydive", "login", "--token"]), \
                patch("skydive.login.getpass", return_value="Bearer example-token"):
            self.assertEqual(login.main(), 0)
        self.assertEqual(login.TOKEN_FILE.read_text(), "example-token")
        self.assertEqual(stat.S_IMODE(login.TOKEN_FILE.stat().st_mode), 0o600)
        self.assertEqual(login.credential(), "example-token")
        with redirect_stdout(output), patch("sys.argv", ["openai-skydive", "logout"]):
            self.assertEqual(login.main(), 0)
        self.assertEqual(login.credential(), "")
        self.assertNotIn("example-token", output.getvalue())

    async def negotiate(self):
        with patch("skydive.auth.aiohttp.ClientSession") as http:
            post = http.return_value.__aenter__.return_value.post = MagicMock()
            response = post.return_value.__aenter__.return_value
            response.status = 201
            response.read = AsyncMock(return_value=b'{"session":{"id":"ok"},"transport":{"type":"webrtc","sdp":"answer"}}')
            answer = await signaler()(Offer("offer", "test", 1, ()))
        return answer, post

    async def test_environment(self):
        os.environ["SKYDIVE_TOKEN"] = "Bearer example-token"
        answer, post = await self.negotiate()
        self.assertEqual(answer.session_id, "ok")
        self.assertEqual(login.credential(), "example-token")
        self.assertEqual(post.call_args.args, ("https://chatgpt.com/realtime/sd",))
        request = post.call_args.kwargs
        self.assertFalse(request["allow_redirects"])
        self.assertEqual(request["headers"]["Authorization"], "Bearer example-token")
        self.assertNotIn(b"example-token", request["data"])
        self.assertEqual(json.loads(request["data"])["session"]["type"], "skydive")

    async def test_simulated_platform(self):
        os.environ["SKYDIVE_TOKEN"] = "example-token"
        for host, expected in (("Linux", "macos"), ("Darwin", "macos"), ("Windows", "windows")):
            with self.subTest(host=host), patch("skydive.auth.platform.system", return_value=host):
                _, post = await self.negotiate()
                session = json.loads(post.call_args.kwargs["data"])["session"]
                self.assertEqual(session["computer"]["platform"], expected)

    async def test_signs_in_when_missing(self):
        with patch("skydive.login.authorize", return_value="fresh-token") as authorize:
            answer, post = await self.negotiate()
        self.assertEqual(answer.session_id, "ok")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer fresh-token")
        authorize.assert_awaited_once_with()
        self.assertEqual(login.TOKEN_FILE.read_text(), "fresh-token")

    def test_browser_login(self):
        with patch("sys.argv", ["openai-skydive", "login"]), \
                patch("skydive.login.authorize", return_value="test-access") as authorize, \
                patch("skydive.login.getpass") as prompt, redirect_stdout(StringIO()):
            self.assertEqual(login.main(), 0)
        authorize.assert_awaited_once_with()
        prompt.assert_not_called()
        self.assertEqual(login.TOKEN_FILE.read_text(), "test-access")

    def test_login_prints_link_before_opening_browser(self):
        from skydive import oauth
        url = "https://auth.openai.com/oauth/authorize?state=sample"
        for outcome in (True, False, OSError(), oauth.webbrowser.Error()):
            with self.subTest(outcome=outcome), redirect_stdout(StringIO()) as output:
                def launch(link):
                    self.assertIn(link, output.getvalue().splitlines())
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome

                with patch.object(oauth.webbrowser, "open", side_effect=launch) as browser:
                    oauth._open_browser(url)
                browser.assert_called_once_with(url)
                self.assertEqual(output.getvalue().count(url), 1)
                self.assertEqual("127.0.0.1:1455" in output.getvalue(), outcome is not True)

    async def test_browser_callback(self):
        from urllib.parse import parse_qs, urlsplit
        from hashlib import sha256
        from base64 import urlsafe_b64encode
        from skydive import oauth
        from aiohttp import web
        from aiohttp.test_utils import make_mocked_request
        app = web.Application()

        async def open_browser(fn, url):
            nonlocal query
            query = parse_qs(urlsplit(url).query)
            handler = next(iter(app.router.routes())).handler
            def request(state):
                return make_mocked_request("GET", "/auth/callback?code=sample&state=" + state,
                                           headers={"Host": "127.0.0.1:1455"})
            with self.assertRaises(web.HTTPBadRequest):
                await handler(request("wrong"))
            await handler(request(query["state"][0]))
            return True

        query = {}
        with patch.object(web, "Application", return_value=app), \
                patch.object(web.TCPSite, "start", AsyncMock()), \
                patch("asyncio.to_thread", open_browser), \
                patch("aiohttp.ClientSession") as session:
            post = session.return_value.__aenter__.return_value.post = MagicMock()
            response = post.return_value.__aenter__.return_value
            response.status = 200
            response.json = AsyncMock(return_value={"access_token": "example"})
            self.assertEqual(await oauth.authorize(), "example")
            self.assertEqual(query["client_id"], ["app_EMoamEEZ73f0CkXaXp7hrann"])
            verifier = post.call_args.kwargs["data"]["code_verifier"]
            challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
            self.assertEqual(query["code_challenge"], [challenge])
            self.assertEqual(post.call_args.kwargs["data"]["client_id"], "app_EMoamEEZ73f0CkXaXp7hrann")
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
