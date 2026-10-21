"""Link verification: periodically check saved application links (RPA Task 5).

A link is considered dead only on a clear signal (404 / 410 or a network
failure). 403 is treated as alive because it usually means bot-blocking
rather than the opportunity having disappeared.
"""
import logging

import requests

from django.utils import timezone

from api.models import BotRun, Opportunity

logger = logging.getLogger(__name__)

DEAD_CODES = {404, 410}
HEADERS = {'User-Agent': 'Mozilla/5.0 (ScholarSync link verifier)'}


def is_alive(url, timeout=15):
    try:
        response = requests.get(url, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if response.status_code == 403:
            return True
        return response.status_code not in DEAD_CODES
    except requests.RequestException:
        return False


def verify_links(source='link_verifier', timeout=15):
    """Check every active opportunity's link and expire the dead ones."""
    run = BotRun.objects.create(source=source, status='running')
    opportunities = Opportunity.objects.filter(status='active', is_active=True)
    run.records_found = opportunities.count()

    expired = []
    for opp in opportunities:
        if not is_alive(opp.application_link, timeout=timeout):
            opp.status = 'expired'
            opp.is_active = False
            opp.save(update_fields=['status', 'is_active'])
            expired.append(opp)
            logger.info("Expired: %s (%s)", opp.title, opp.application_link)

    run.status = 'success'
    run.finished_at = timezone.now()
    run.save()
    return {'run': run, 'expired': expired}
