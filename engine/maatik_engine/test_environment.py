"""Maatik-test only: every Modal command that deploys or runs this code must target the
separate Modal environment "maatik-test", so nothing can land on the main site's apps,
volume or secrets (which live in the workspace's default environment).

Checked when modal_app.py is imported on the local machine by `modal deploy`, `modal run`,
`modal serve` or `modal shell`. Inside Modal's containers and in the unit tests it does nothing.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

TEST_ENVIRONMENT = "maatik-test"
_COMMANDS = {"deploy", "run", "serve", "shell"}


def chosen_environment(argv: list[str], env: dict[str, str]) -> str | None:
    """The environment a modal CLI call targets: --env/-e wins over MODAL_ENVIRONMENT."""
    chosen = None
    for i, a in enumerate(argv):
        if a in ("--env", "-e") and i + 1 < len(argv):
            chosen = argv[i + 1]
        elif a.startswith("--env="):
            chosen = a.split("=", 1)[1]
    return chosen or env.get("MODAL_ENVIRONMENT")


def is_modal_command(argv: list[str]) -> bool:
    if len(argv) < 2 or argv[1] not in _COMMANDS:
        return False
    prog = Path(argv[0]).name
    return prog == "modal" or "modal" in Path(argv[0]).parts


def check_deploy_environment(argv: list[str] | None = None, env: dict[str, str] | None = None,
                             local: bool | None = None) -> None:
    argv = list(sys.argv if argv is None else argv)
    env = dict(os.environ if env is None else env)
    if local is None:
        try:
            import modal

            local = modal.is_local()
        except Exception:  # noqa: BLE001
            local = True
    if not local or not is_modal_command(argv):
        return
    got = chosen_environment(argv, env)
    if got != TEST_ENVIRONMENT:
        raise SystemExit(
            f"Maatik-test: refusing to {argv[1]} into Modal environment {got!r}. "
            f"Use MODAL_ENVIRONMENT={TEST_ENVIRONMENT} (the main site lives elsewhere)."
        )
