"""Connect a Gmail inbox. Run once by hand from backend/: python -m app.gmail.login

It opens the browser and saves the login to GMAIL_TOKEN_FILE. It never prints a token.
"""

import os
import sys
import tempfile
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from app.core.config import settings
from app.gmail.client import SCOPES


def save_token(path: Path, token_json: str) -> None:
    """Write the file so that only its owner can ever read it, and never leave half a file."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # mkstemp creates the file with permissions 600.
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix="gmail_token-")
    try:
        with os.fdopen(descriptor, "w") as file:
            file.write(token_json)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def log_in(client_secret_file: Path) -> Credentials:
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_file), SCOPES)
    try:
        # "consent" makes Google return a refresh token on every login, not only the first.
        credentials = flow.run_local_server(
            port=0, prompt="consent", authorization_prompt_message=None
        )
    except Warning:  # Raised by oauthlib when the granted scopes differ from the requested ones.
        sys.exit("Not connected: allow both permissions (read and send) in the browser.")
    if not set(SCOPES) <= set(credentials.granted_scopes or credentials.scopes or []):
        sys.exit("Not connected: allow both permissions (read and send) in the browser.")
    return credentials


def main() -> None:
    client_secret_file = settings.gmail_client_secret_file
    if not client_secret_file.is_file():
        sys.exit(f"Not connected: {client_secret_file} does not exist. See the README.")
    credentials = log_in(client_secret_file)
    with build("gmail", "v1", credentials=credentials, cache_discovery=False) as service:
        address = service.users().getProfile(userId="me").execute()["emailAddress"]
    save_token(settings.gmail_token_file, credentials.to_json())
    print(address)


if __name__ == "__main__":
    main()
