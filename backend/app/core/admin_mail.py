"""Security mail transport with a fixed SES destination and EC2 role credentials."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class SecurityMail:
    delivery_id: str
    action: str
    recipient: str
    subject: str
    text: str


class MailProvider(Protocol):
    def send(self, message: SecurityMail) -> None: ...


class ConsoleMail:
    def send(self, message: SecurityMail) -> None:
        logger.info(
            "admin_security_mail_console",
            extra={"delivery_id": message.delivery_id, "action": message.action},
        )


class SesMail:
    def __init__(self, region: str, sender: str) -> None:
        self._region, self._sender = region, sender
        self._client: Any = None

    def _connect(self) -> Any:
        from botocore.config import Config
        from botocore.credentials import CredentialResolver, InstanceMetadataProvider
        from botocore.session import Session
        from botocore.utils import METADATA_BASE_URL, InstanceMetadataFetcher, get_environ_proxies

        # SDK debug output can contain mail bodies and signed HTTP headers.
        logging.getLogger("botocore").setLevel(logging.CRITICAL + 1)
        if get_environ_proxies(METADATA_BASE_URL):
            raise RuntimeError("EC2 instance metadata must bypass outbound proxies")
        session = Session()
        fetcher = InstanceMetadataFetcher(
            timeout=1, num_attempts=1, config={"ec2_metadata_v1_disabled": True}
        )
        session.register_component(
            "credential_provider", CredentialResolver([InstanceMetadataProvider(fetcher)])
        )
        return session.create_client(
            "sesv2",
            region_name=self._region,
            endpoint_url=f"https://email.{self._region}.amazonaws.com",
            config=Config(
                connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 1}, proxies={}
            ),
        )

    def send(self, message: SecurityMail) -> None:
        if self._client is None:
            self._client = self._connect()
        response = self._client.send_email(
            FromEmailAddress=self._sender,
            Destination={"ToAddresses": [message.recipient]},
            Content={
                "Simple": {
                    "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                    "Body": {"Text": {"Data": message.text, "Charset": "UTF-8"}},
                }
            },
            EmailTags=[{"Name": "delivery_id", "Value": message.delivery_id}],
        )
        if not isinstance(response.get("MessageId"), str) or not response["MessageId"]:
            raise RuntimeError("SES acceptance was not confirmed")
