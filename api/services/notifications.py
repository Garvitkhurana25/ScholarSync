"""Email delivery for match alerts, routed through admin EmailSettings."""
import logging

from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape

from api.services.email import get_email_connection, get_sender

logger = logging.getLogger(__name__)


def send_notification_email(profile, opportunity, notification):
    """Send the personalized alert email (plain text + HTML with a clickable
    apply link). Failures are logged, never fatal."""
    email = getattr(profile.user, 'email', '') or ''
    if not email:
        return

    name = profile.full_name or profile.user.username
    apply_link = opportunity.application_link or ''
    subject = f"[ScholarSync] New {opportunity.opportunity_type} matches your profile"

    text = (
        f"Hi {name},\n\n"
        f"We found a new {opportunity.opportunity_type} that matches your profile:\n\n"
        f"  {opportunity.title}\n\n"
        f"Description:\n{opportunity.description or 'N/A'}\n\n"
    )
    if opportunity.deadline:
        text += f"Deadline: {opportunity.deadline:%d %b %Y}\n\n"
    if apply_link:
        text += f"Apply here: {apply_link}\n\n"
    text += "Manage your skills and preferences on your ScholarSync profile page."

    # HTML part: escape user-supplied fields so the markup can't be broken.
    html = (
        f"<p>Hi {escape(name)},</p>\n"
        f"<p>We found a new <strong>{escape(opportunity.opportunity_type)}</strong> "
        f"that matches your profile:</p>\n"
        f"<h3>{escape(opportunity.title)}</h3>\n"
        f"<p>{escape(opportunity.description or 'N/A')}</p>\n"
    )
    if opportunity.deadline:
        html += f"<p><strong>Deadline:</strong> {opportunity.deadline:%d %b %Y}</p>\n"
    if apply_link:
        html += (
            f'<p><a href="{escape(apply_link)}" '
            f'style="display:inline-block;background:#2563eb;color:#ffffff;'
            f'padding:10px 18px;border-radius:6px;text-decoration:none;">'
            f'Apply here</a></p>\n'
        )
    html += ("<p style='color:#64748b;font-size:12px;margin-top:24px;'>"
             "Manage your skills and preferences on your ScholarSync profile page.</p>")

    try:
        connection = get_email_connection()
        message = EmailMultiAlternatives(subject, text, get_sender(), [email],
                                         connection=connection)
        message.attach_alternative(html, 'text/html')
        message.send()
        notification.email_sent = True
        notification.save(update_fields=['email_sent'])
    except Exception as exc:
        logger.error(
            "Failed to email %s about %r: %s",
            email, opportunity.title, exc,
        )
