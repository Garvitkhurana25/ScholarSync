"""SMTP delivery for alert emails, honoring admin-configured EmailSettings.

``get_email_connection()`` returns an SMTP backend built from the EmailSettings
singleton row when it is enabled and has a username; otherwise it falls back to
Django's settings-driven backend (env SMTP, or the console backend in dev).
"""
import logging

from django.conf import settings
from django.core.mail import EmailMessage, get_connection

from api.models import EmailSettings

logger = logging.getLogger(__name__)


def get_email_connection():
    """An email backend connection honoring admin EmailSettings when present."""
    cfg = EmailSettings.load()
    if cfg and cfg.enabled and cfg.username:
        try:
            return get_connection(
                backend='django.core.mail.backends.smtp.EmailBackend',
                host=cfg.host,
                port=cfg.port,
                use_tls=cfg.use_tls,
                username=cfg.username,
                password=cfg.password,
                fail_silently=False,
            )
        except Exception as exc:
            logger.error('Failed to build SMTP connection from EmailSettings: %s', exc)
    return get_connection()


def get_sender():
    """From-address: admin-configured, else Django's default."""
    cfg = EmailSettings.load()
    if cfg and cfg.from_email:
        return cfg.from_email
    return settings.DEFAULT_FROM_EMAIL


def send_test_email(recipient):
    """Send a test message; returns the backend class name actually used."""
    connection = get_email_connection()
    message = EmailMessage(
        '[ScholarSync] Test email',
        'This is a test message from ScholarSync. '
        'If you received it, your email settings work.',
        get_sender(),
        [recipient],
        connection=connection,
    )
    message.send()
    return connection.__class__.__name__
