"""Independent Flask/Redis/SQL observer; bearer travels over private stdin only."""

import sys

from app import create_app
from app.errors import Unauthorized
from app.services import sessions


def main():
    bearer = sys.stdin.readline().strip()
    app = create_app("testing")
    with app.app_context():
        sessions.authenticate(bearer)
        print("authenticated", flush=True)
        if sys.stdin.readline().strip() != "recheck":
            raise RuntimeError("Parent did not release observer")
        try:
            sessions.authenticate(bearer)
        except Unauthorized:
            print("revoked", flush=True)
        else:
            print("unexpected authority", flush=True)


if __name__ == "__main__":
    main()
