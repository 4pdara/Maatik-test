"""The website (web/) on Modal, next to the engine.

Deployed by .github/workflows/deploy-web.yml. The Next.js app is built inside the
image (standalone output) and served by Node. It reads:
    MAATIK_API_TOKEN       from the Modal secret maatik-test-engine-api (written by the engine deploy)
    MAATIK_ENGINE_URL      from the Modal secret maatik-test-engine-url (written by the engine deploy)
    MAATIK_WEB_PASSWORD    from the Modal secret maatik-test-web (written from the GitHub secret)

Maatik-test: deployed only into the separate Modal environment "maatik-test" (checked below).
MAATIK_REQUIRE_PASSWORD=1 makes the site refuse to run without a password.

Cost: the container stops after 5 idle minutes; while it runs it is half a core and
512 MiB, about 3 cents an hour at Modal's list prices (25.11.2026).
"""

import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import modal

TEST_ENVIRONMENT = "maatik-test"


def _check_deploy_environment() -> None:
    """Same rule as engine/maatik_engine/test_environment.py: deploy only into maatik-test."""
    argv = sys.argv
    if not modal.is_local() or len(argv) < 2 or argv[1] not in {"deploy", "run", "serve", "shell"}:
        return
    chosen = None
    for i, a in enumerate(argv):
        if a in ("--env", "-e") and i + 1 < len(argv):
            chosen = argv[i + 1]
        elif a.startswith("--env="):
            chosen = a.split("=", 1)[1]
    chosen = chosen or os.environ.get("MODAL_ENVIRONMENT")
    if chosen != TEST_ENVIRONMENT:
        raise SystemExit(f"Maatik-test: refusing to {argv[1]} into Modal environment {chosen!r}.")


_check_deploy_environment()

WEB_DIR = Path(__file__).parent
PORT = 3000

image = (
    modal.Image.from_registry("node:22.23.0-bookworm-slim", add_python="3.12")
    .add_local_dir(
        WEB_DIR, "/app", copy=True,
        ignore=["node_modules", ".next", ".env", ".env.local", "*.tsbuildinfo", "modal_web.py"],
    )
    .run_commands(
        "cd /app && npm ci --no-audit --no-fund",
        "cd /app && NEXT_TELEMETRY_DISABLED=1 npx next build",
        # The standalone server does not include the static files; copy them next to it.
        "cp -r /app/.next/static /app/.next/standalone/.next/static && cp -r /app/public /app/.next/standalone/public",
    )
)

app = modal.App("maatik-test-web", image=image)


def _wake_engine(engine_url: str) -> None:
    try:
        urllib.request.urlopen(f"{engine_url.rstrip('/')}/v1/health", timeout=30).close()
    except Exception:  # noqa: BLE001 - "unauthorized" is an answer too: it is awake
        pass


@app.function(
    secrets=[
        modal.Secret.from_name("maatik-test-engine-api", required_keys=["MAATIK_API_TOKEN"]),
        modal.Secret.from_name("maatik-test-engine-url", required_keys=["MAATIK_ENGINE_URL"]),
        modal.Secret.from_name("maatik-test-web", required_keys=["MAATIK_WEB_PASSWORD"]),
    ],
    cpu=0.5,
    memory=512,
    scaledown_window=300,
    timeout=3600,
)
@modal.concurrent(max_inputs=50)
@modal.web_server(PORT, startup_timeout=60, label="maatik-test-web")
def web():
    env = dict(os.environ, PORT=str(PORT), HOSTNAME="0.0.0.0", NODE_ENV="production",
               NEXT_TELEMETRY_DISABLED="1", MAATIK_REQUIRE_PASSWORD="1")
    # The engine sleeps too: woken now, together with the site, and not only when the first screen asks.
    threading.Thread(target=_wake_engine, args=(env["MAATIK_ENGINE_URL"],), daemon=True).start()
    subprocess.Popen(["node", "server.js"], cwd="/app/.next/standalone", env=env)
