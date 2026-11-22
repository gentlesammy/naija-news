"""Independent account contender. Synthetic credentials travel over private stdin."""

import base64
import json
import sys
from datetime import datetime
from uuid import uuid4

from app import create_app
from app.core.credentials import Keyring
from app.errors import Conflict, Unauthorized
from app.services import admin_accounts as accounts
from app.services import admin_security as security
from app.services import sessions
from app.services.audit import AuditContext


def main():
    payload = json.loads(sys.stdin.readline())
    app = create_app("testing")
    app.extensions["admin_credential_keyring"] = Keyring(
        "test", {"test": base64.b64decode(payload["key"])}
    )
    sessions.now = lambda: datetime.fromisoformat(payload["stamp"])
    with app.app_context():
        print("ready", flush=True)
        if sys.stdin.readline().strip() != "consume":
            raise RuntimeError("Missing parent release")
        audit = AuditContext(uuid4().hex)
        try:
            kind = payload["kind"]
            if kind == "login":
                accounts.complete(payload["code"], security.Preauth(**payload["context"]), audit)
            elif kind == "invite":
                accounts.accept_invite(
                    payload["token"],
                    payload["password"],
                    security.Preauth(**payload["context"]),
                    audit,
                )
            elif kind == "recovery":
                accounts.recover(
                    payload["email"],
                    payload["password"],
                    payload["code"],
                    security.Preauth(**payload["context"]),
                    audit,
                )
            else:
                actor = sessions.authenticate(payload["bearer"])
                accounts.manage(actor, actor.user_id, {"active": False}, audit)
            print("accepted", flush=True)
        except (Unauthorized, Conflict):
            print("rejected", flush=True)


if __name__ == "__main__":
    main()
