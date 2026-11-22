"""Real Celery worker and beat with a local, one-failure mail provider."""

from app.core.admin_mail import SecurityMail
from app.extensions import redis_client
from tests.phase8a_https import fixture_app


class FaultOnceMail:
    def send(self, message: SecurityMail) -> None:
        store = redis_client.client
        if store.set("phase8a:mail:failed", "1", nx=True):
            raise OSError("Synthetic provider unavailable")
        store.sadd("phase8a:mail:delivered", message.delivery_id)


app = fixture_app()
app.extensions["admin_mail"] = FaultOnceMail()
celery = app.extensions["celery"]
