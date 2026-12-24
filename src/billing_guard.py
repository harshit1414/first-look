"""Billing guard: make sure each run is paid for the way we intended.

Two modes:
  subscription (default)  uses your own Claude login, so runs count against the
                          plan's usage limits and no API key is billed.
  api                     uses the capped API key in this project's .env.

Why a guard is needed: another key may be set for every program on a Mac, and
Claude uses any key it finds ahead of the login.

A shared edition (a copy made for someone else) allows api only.

It works in two steps, both used by src/claude.py:
  1. prepare_environment(mode) removes inherited keys before Claude starts.
  2. check_account(account, mode) reads which account Claude says it will use,
     BEFORE any prompt is sent, and stops the run if it's the wrong one.

To check the .env key (prints only yes or no):

    .venv/bin/python -m src.billing_guard
"""

import os
import sys
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
KEY_NAME = "ANTHROPIC_API_KEY"
SHARED_MARKER = Path(__file__).resolve().parent.parent / "SHARED_EDITION"
BILLING_MODES = ("subscription", "api")


class BillingGuardError(RuntimeError):
    """The run would be billed the wrong way, so it must stop."""


def is_shared_edition():
    return SHARED_MARKER.exists()


def remove_inherited_credentials():
    """Drop every setting that could redirect billing away from the Claude login."""
    for name in list(os.environ):
        # ANTHROPIC_* covers the key, auth token and base URL (which server to call).
        # CLAUDE_CODE_USE_* would switch to another cloud provider's billing.
        if name.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_")):
            del os.environ[name]


def use_project_key(env_file=ENV_FILE):
    """Replace any inherited key with the one in .env, or stop. Never prints it."""
    # Remove first, so a failure below can't leave the old key in use.
    remove_inherited_credentials()

    env_file = Path(env_file)
    if not env_file.is_file():
        raise BillingGuardError("Stopped: this project has no .env file.")

    key = (dotenv_values(env_file, interpolate=False).get(KEY_NAME) or "").strip()
    if not key:
        raise BillingGuardError(f"Stopped: .env has no {KEY_NAME}.")
    if not key.startswith("sk-ant-"):
        raise BillingGuardError(
            f"Stopped: {KEY_NAME} in .env doesn't look like an Anthropic key."
        )
    os.environ[KEY_NAME] = key


def prepare_environment(mode):
    """Step 1: set up credentials for the chosen mode, before Claude starts."""
    if mode == "subscription" and is_shared_edition():
        raise BillingGuardError("Stopped: this copy works with an API key only.")
    if mode == "subscription":
        remove_inherited_credentials()
    elif mode == "api":
        use_project_key()
    else:
        raise BillingGuardError(f"Stopped: unknown billing mode {mode!r}.")


def check_key_source(source, mode):
    """Stop unless the key Claude reports using matches the mode."""
    expected = {None, "none"} if mode == "subscription" else {KEY_NAME}
    if source not in expected:
        raise BillingGuardError(
            f"Stopped: {mode} billing was asked for, but Claude's key source is {source or 'none'}."
        )


def check_account(account, mode):
    """Step 2: check the account Claude reports, before sending any prompt."""
    check_key_source(account.get("apiKeySource"), mode)
    if mode == "subscription" and not account.get("subscriptionType"):
        raise BillingGuardError(
            "Stopped: no Claude subscription login found. Run `claude` in Terminal and sign in."
        )


def main():
    try:
        use_project_key()
    except BillingGuardError:
        print("key found: no")
        return 1
    print("key found: yes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
