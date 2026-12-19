"""Authenticate the examples without running a desktop client."""
import os
import platform

import aiohttp
from .signaling import SessionSignaler
from .login import sign_in


def signaler(*, context="Simulation only. No desktop access. Press one letter key at a time."):
    """Use the saved Skydive credential, signing in through the browser when none is saved."""

    async def exchange(body):
        headers = {"Authorization": f"Bearer {await sign_in()}", "Content-Type": "application/json"}
        if account := os.getenv("SKYDIVE_ACCOUNT_ID"):
            headers["chatgpt-account-id"] = account
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
            async with http.post("https://chatgpt.com/realtime/sd", data=body,
                                 headers=headers, allow_redirects=False) as response:
                return response.status, await response.read()

    session = {
        "type": "skydive", "input": [], "frame_telemetry": True,
        "context": context,
        "computer": {
            # Skydive accepts only macos and windows for the simulated computer.
            "platform": "windows" if platform.system() == "Windows" else "macos",
            "reasoning_effort": "xhigh", "inspect": False,
            "keyboard": {"keys": list("abcdefghijklmnopqrstuvwxyz"), "symbolic_hotkeys": []},
            "command_extensions": [], "drawing": {"supported": []}, "previews": [],
            "timing": {"client_action_freshness": True, "sleep_mode": "relative",
                       "client_monotonic": True},
        },
    }
    return SessionSignaler(exchange, session, instant_connect=True)
