"""Provider and offline dataset contracts, without network access."""

import hashlib
import logging
import secrets
from unittest.mock import Mock
from uuid import uuid4

import pytest
from botocore.session import Session
from botocore.utils import InstanceMetadataFetcher

from app import create_app
from app.config import ConfigError, configure_admin_delivery
from app.core import admin_country
from app.core.admin_mail import ConsoleMail, SecurityMail, SesMail


@pytest.mark.parametrize(
    "address",
    [
        None,
        "invalid",
        "127.0.0.1",
        "10.1.2.3",
        "100.64.0.2",
        "192.0.2.1",
        "fe80::1%eth0",
        "224.0.0.1",
        "ff02::1",
        "::ffff:10.1.2.3",
    ],
)
def test_non_public_addresses_do_not_reach_reader(address):
    lookup = Mock(return_value="NG")
    assert admin_country.resolve_country(address, lookup) is None
    lookup.assert_not_called()


def test_resolver_rejects_unknown_data_and_normalizes_mapped_addresses():
    lookup = Mock(side_effect=["NG", "ZZ", "fr", None])
    assert admin_country.resolve_country("::ffff:8.8.8.8", lookup) == "NG"
    lookup.assert_called_once_with("8.8.8.8")
    for _ in range(3):
        assert admin_country.resolve_country("2606:4700:4700::1111", lookup) is None


def test_local_dataset_is_verified_before_open_and_wrong_type_is_closed(tmp_path, monkeypatch):
    path = tmp_path / "country.mmdb"
    data = b"synthetic country bytes"
    path.write_bytes(data)
    reader = Mock()
    reader.metadata.return_value.database_type = "DBIP-Country-Lite"
    reader.get.return_value = {"country": {"iso_code": "NG"}}
    opener = Mock(return_value=reader)
    monkeypatch.setattr(admin_country, "open_database", opener)
    with pytest.raises(ValueError, match="checksum"):
        admin_country.load_country_lookup(path, "0" * 64)
    opener.assert_not_called()
    digest = hashlib.sha256(data).hexdigest()
    assert admin_country.load_country_lookup(path, digest)("8.8.8.8") == "NG"
    reader.metadata.return_value.database_type = "DBIP-City-Lite"
    with pytest.raises(ValueError, match="type"):
        admin_country.load_country_lookup(path, digest)
    reader.close.assert_called_once()


def test_country_config_fails_closed_for_enabled_production_admin(tmp_path):
    app = create_app("testing")
    assert "admin_country_lookup" not in app.extensions
    assert "recover-admin-notifications" not in app.config["CELERY"]["beat_schedule"]
    assert "admin_mail" not in app.extensions
    cfg = dict(app.config, APP_ENV="production", ADMIN_CREDENTIALS_ENABLED=True)
    with pytest.raises(ConfigError, match="MMDB"):
        configure_admin_delivery(cfg)
    cfg.update(ADMIN_COUNTRY_DATABASE=str(tmp_path / "absent.mmdb"), ADMIN_COUNTRY_SHA256="0" * 64)
    with pytest.raises(ConfigError, match="Cannot load"):
        configure_admin_delivery(cfg)
    cfg["ADMIN_NOTIFICATION_PROVIDER"] = "console"
    with pytest.raises(ConfigError, match="unavailable in production"):
        configure_admin_delivery(cfg)
    with pytest.raises(ConfigError, match="requires production"):
        create_app("testing", overrides={"ADMIN_NOTIFICATION_PROVIDER": "ses"})


def test_console_has_schedule_and_logs_only_redacted_summary(caplog):
    app = create_app("testing", overrides={"ADMIN_NOTIFICATION_PROVIDER": "console"})
    assert "admin_invite_delivery_keyring" not in app.extensions
    assert app.config["CELERY"]["beat_schedule"]["recover-admin-notifications"]["schedule"] == 30
    delivery_id, proof = str(uuid4()), secrets.token_urlsafe(32)
    message = SecurityMail(delivery_id, "invite.private", "private@example.test", "Private", proof)
    with caplog.at_level(logging.INFO, logger="app.core.admin_mail"):
        ConsoleMail().send(message)
    assert caplog.records[-1].delivery_id == delivery_id
    assert proof not in caplog.text and message.recipient not in caplog.text
    assert proof not in repr(message)


def test_ses_uses_iam_only_fixed_endpoint_and_single_recipient(monkeypatch):
    create_client = Mock()
    register_component = Mock()
    monkeypatch.setattr(Session, "register_component", register_component)
    monkeypatch.setattr(Session, "create_client", create_client)
    monkeypatch.setattr("botocore.utils.get_environ_proxies", lambda _: {})
    monkeypatch.setattr(
        InstanceMetadataFetcher, "retrieve_iam_role_credentials", Mock(side_effect=AssertionError)
    )
    create_client.return_value.send_email.return_value = {"MessageId": "synthetic-id"}
    logger = logging.getLogger("botocore")
    original_level = logger.level
    try:
        mailer = SesMail("eu-west-1", "sender@example.test")
        msg = SecurityMail(
            str(uuid4()), "invite.private", "recipient@example.test", "Invite", "text"
        )
        mailer.send(msg)
        mailer.send(msg)
    finally:
        logger.setLevel(original_level)
    assert any(
        name == "credential_provider" and [p.METHOD for p in resolver.providers] == ["iam-role"]
        for name, resolver in (call.args for call in register_component.call_args_list)
        if name == "credential_provider"
    )
    create_client.assert_called_once()
    kwargs = create_client.call_args.kwargs
    assert kwargs["endpoint_url"] == "https://email.eu-west-1.amazonaws.com"
    assert kwargs["config"].retries == {"total_max_attempts": 1}
    sent = create_client.return_value.send_email.call_args.kwargs
    assert sent["Destination"] == {"ToAddresses": [msg.recipient]}
    assert sent["EmailTags"] == [{"Name": "delivery_id", "Value": msg.delivery_id}]
