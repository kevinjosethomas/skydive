"""Save a Skydive credential in a private file under the user config directory."""
import argparse
import asyncio
from getpass import getpass
import os
from pathlib import Path
import platformdirs
import sys
import warnings

import aiohttp

from .oauth import authorize

TOKEN_FILE = Path(platformdirs.user_config_dir("openai-skydive")) / "token"


def _clean(value):
    return (value or "").strip().removeprefix("Bearer ").strip()


def credential():
    if token := _clean(os.environ.get("SKYDIVE_TOKEN")):
        return token
    try:
        return _clean(TOKEN_FILE.read_text())
    except OSError:
        return ""


def _save(token):
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write(token)


async def sign_in():
    """Return the saved token, signing in through the browser when none is saved."""
    if token := credential():
        return token
    token = await authorize()
    _save(token)
    return token


def main():
    parser = argparse.ArgumentParser(prog="openai-skydive")
    parser.add_argument("command", choices=["login", "status", "logout"])
    parser.add_argument("--token", action="store_true", help="paste an existing token instead of opening a browser")
    args = parser.parse_args()
    if args.token and args.command != "login":
        parser.error("--token applies only to login")
    try:
        if args.command == "login":
            if args.token:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", UserWarning)
                    token = _clean(getpass("Skydive token: "))
            else:
                token = asyncio.run(authorize())
            if not token or not token.isascii() or any(c.isspace() for c in token):
                parser.error("Expected a single Skydive token.")
            _save(token)
            print(f"Token saved to {TOKEN_FILE}.")
        elif args.command == "status":
            if not credential():
                print("No Skydive token configured.")
                return 1
            print("Using SKYDIVE_TOKEN." if _clean(os.getenv("SKYDIVE_TOKEN")) else f"Token in {TOKEN_FILE}.")
        else:
            if TOKEN_FILE.exists():
                TOKEN_FILE.unlink()
            print("No saved token remains.")
            if os.getenv("SKYDIVE_TOKEN"):
                print("Unset SKYDIVE_TOKEN to stop using the environment credential.")
    except (KeyboardInterrupt, EOFError, UserWarning):
        print("Login cancelled.", file=sys.stderr)
        return 1
    except (TimeoutError, OSError, aiohttp.ClientError, ValueError):
        print("Login failed. Check your connection and that local port 1455 is free.", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0
