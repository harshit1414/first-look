"""Who pays for a run: your Claude plan, or an API key.

The choice is kept in settings.json and the key in .env. Both stay on this Mac.
The Claude plan is offered only when settings.json has "allow_plan": true, which
is off by default. Copies made for other people are "shared editions" and use an
API key only, because Anthropic doesn't allow apps given to others to use a
Claude plan login.
"""

import json
import os
import urllib.error
import urllib.request

from dotenv import dotenv_values, set_key

from src import billing_guard
from src.billing_guard import KEY_NAME, BillingGuardError, is_shared_edition
from src.config import PROJECT

SETTINGS_FILE = PROJECT / "settings.json"
# Title and note for the second payment choice. The page gets these only when it is switched on.
PLAN_CHOICE = ("My Claude plan", "$0 a deck. Uses your Pro or Max limits. Only on your own Mac.")


def key_saved():
    env_file = billing_guard.ENV_FILE
    return env_file.is_file() and bool(dotenv_values(env_file, interpolate=False).get(KEY_NAME))


def saved():
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def allow_plan():
    """Off unless settings.json on this Mac says "allow_plan": true. Never in a shared copy."""
    return not is_shared_edition() and saved().get("allow_plan") is True


def billing():
    """The saved choice, if the Claude plan is switched on here. Otherwise the API key."""
    if not allow_plan():
        return "api"
    return "api" if saved().get("billing") == "api" else "subscription"


def save_billing(mode):
    if mode == "subscription" and not allow_plan():
        raise BillingGuardError("This copy works with an API key only.")
    if mode == "api" and not key_saved():
        raise BillingGuardError("Add an API key first.")
    SETTINGS_FILE.write_text(json.dumps({**saved(), "billing": mode}))


def key_works(key):
    """Ask Anthropic for its list of models, which is free. None means no answer."""
    request = urllib.request.Request(
        "https://api.anthropic.com/v1/models?limit=1",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15):
            return True
    except urllib.error.HTTPError as error:
        return False if error.code in (401, 403) else None
    except OSError:
        return None


def save_key(key):
    """Check the key, then store it in .env, readable only by this Mac user."""
    key = key.strip()
    if not key.startswith("sk-ant-") or len(key.split()) != 1:
        raise BillingGuardError("That doesn't look like an Anthropic API key. It should start with sk-ant-.")
    if key_works(key) is False:
        raise BillingGuardError("Anthropic didn't accept that key. Check it was copied in full.")
    env_file = billing_guard.ENV_FILE
    os.close(os.open(env_file, os.O_CREAT, 0o600))
    env_file.chmod(0o600)
    set_key(env_file, KEY_NAME, key)
    env_file.chmod(0o600)
