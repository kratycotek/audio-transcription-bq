"""Signs in if needed, then opens the page. Stop it with Ctrl+C."""

import shutil
import subprocess
import tempfile
import threading
import webbrowser
from pathlib import Path

import google.auth
import uvicorn
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request

from app.calls import GoogleCalls
from app.server import create_app
from app.settings import load_settings

PORT = 8766
SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def sign_in() -> None:
    try:
        google.auth.default(scopes=[SCOPE])[0].refresh(Request())
    except GoogleAuthError:
        gcloud = shutil.which("gcloud")
        if not gcloud:
            raise SystemExit("Install the gcloud CLI first: https://cloud.google.com/sdk/docs/install") from None
        print("Sign in with your work account in the browser window that opens.")
        if subprocess.run([gcloud, "auth", "application-default", "login"]).returncode:
            raise SystemExit("Google sign-in didn't finish. Try again.") from None


def main() -> None:
    sign_in()
    address = f"http://localhost:{PORT}"
    print(f"Open {address} (stop with Ctrl+C)")
    threading.Timer(1, webbrowser.open, [address]).start()
    # The recordings are deleted when the page is stopped.
    with tempfile.TemporaryDirectory(prefix="validate-ui-") as folder:
        uvicorn.run(
            create_app(GoogleCalls(load_settings(), Path(folder))), host="127.0.0.1", port=PORT, log_level="warning"
        )


if __name__ == "__main__":
    main()
