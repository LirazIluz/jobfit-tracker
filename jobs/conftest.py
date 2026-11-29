import pytest


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    """Tests never connect to a real mailbox, even when .env has email settings."""
    for name in ["EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "EMAIL_IMAP_HOST", "ALERT_SENDERS"]:
        monkeypatch.delenv(name, raising=False)
