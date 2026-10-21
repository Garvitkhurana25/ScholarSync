"""Python keyword libraries used by the Robot Framework scraper suites.

Keeping the per-card DOM parsing here (instead of in .robot files) makes the
suites readable and the selectors easy to adjust when a target site changes.

Robot Framework registers each function as a keyword named after it with
underscores turned into spaces, e.g. ``parse_internshala_cards`` becomes
``Parse Internshala Cards``.
"""
import re

from selenium.webdriver.common.by import By


def _text(element, selector, default=''):
    try:
        found = element.find_element(By.CSS_SELECTOR, selector)
        return found.text.strip()
    except Exception:
        return default


def parse_internshala_cards(elements):
    """Turn Internshala listing cards into opportunity dicts."""
    results = []
    for card in elements or []:
        try:
            title_el = card.find_element(By.CSS_SELECTOR, 'a.job-title-href')
            title = title_el.text.strip()
            link = title_el.get_attribute('href')
        except Exception:
            continue
        if not title or not link:
            continue

        company = _text(card, 'a.company_name')
        stipend = _text(card, 'td.stipend') or _text(card, 'div.stipend') or _text(card, '.stipend')

        description = f'Internship at {company}' if company else 'Internship listing from Internshala'
        if stipend:
            description += f' — Stipend: {stipend}'

        results.append({
            'title': title,
            'opportunity_type': 'Internship',
            'description': description,
            'application_link': link,
        })
    return results


def parse_freshersnow_scholarships(html):
    """Parse India scholarship links out of a freshersnow.com page's HTML.

    ``/scholarships/`` is a curated article: headings followed by
    ``<ul><li><a href="https://www.freshersnow.com/<slug>/">Name</a>`` lists.
    Scholarship detail pages carry the word "scholarship" in the slug, which
    cleanly separates them from navigation and other-article links. Returns
    India opportunity dicts (title + link), deduped on the URL.
    """
    if isinstance(html, bytes):
        html = html.decode('utf-8', 'replace')

    seen = set()
    results = []
    for href, raw_title in re.findall(
            r'<a[^>]+href="(https?://(?:www\.)?freshersnow\.com/[^"/]+/)"[^>]*>(.*?)</a>',
            html, re.S | re.I):
        slug = href.rstrip('/').rsplit('/', 1)[-1]
        if 'scholarship' not in slug.lower():
            continue
        if href in seen:
            continue
        seen.add(href)
        title = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', raw_title)).strip()
        if not title:
            title = slug.replace('-', ' ').title()
        results.append({
            'title': title,
            'opportunity_type': 'Scholarship',
            'description': 'India scholarship listing from freshersnow.com',
            'application_link': href,
        })
    return results


def _make_internship(title, link, company='', stipend='', source='a listing site'):
    """Build an Internship record dict (shared by the internship parsers)."""
    description = f'Internship at {company}' if company else f'Internship listing from {source}'
    if stipend:
        description += f' — Stipend: {stipend}'
    return {
        'title': title,
        'opportunity_type': 'Internship',
        'description': description,
        'application_link': link,
    }


def _company_near(element, selectors, depth=4):
    """Walk up a few ancestors from ``element`` looking for a company label.

    Best-effort only - site markups differ and the company may live several
    levels above the title anchor, so an empty string is an acceptable result.
    """
    scope = element
    for _ in range(depth):
        for selector in selectors:
            company = _text(scope, selector)
            if company:
                return company
        try:
            scope = scope.find_element(By.XPATH, '..')
        except Exception:
            break
    return ''


def _indeed_canonical(url):
    """Normalize an Indeed ``/rc/clk`` redirect to a stable ``viewjob`` URL.

    Indeed appends a per-session ``bb`` token to the redirect link, which would
    make the same job look new on every scrape. Keeping only the ``jk`` job key
    gives a stable dedupe key and a working job page.
    """
    match = re.search(r'jk=([^&]+)', url)
    if match:
        return f'https://in.indeed.com/viewjob?jk={match.group(1)}'
    return url


def parse_indeed_cards(elements):
    """Turn Indeed title anchors into opportunity dicts (absolute hrefs)."""
    results = []
    for element in elements or []:
        try:
            title = element.text.strip()
            link = _indeed_canonical(element.get_attribute('href') or '')
        except Exception:
            continue
        if not title or not link:
            continue
        company = _company_near(element, ('span[data-testid="company-name"]', '.companyName'))
        results.append(_make_internship(title, link, company, source='Indeed'))
    return results


def parse_hellointern_cards(elements):
    """Turn HelloIntern title anchors into opportunity dicts (best-effort)."""
    results = []
    for element in elements or []:
        try:
            title = element.text.strip()
            link = element.get_attribute('href') or ''
        except Exception:
            continue
        if not title or not link:
            continue
        company = _company_near(element, ('.company-name', '.company'))
        results.append(_make_internship(title, link, company, source='HelloIntern'))
    return results


def _linkedin_slug(url):
    """Derive ``(title, company)`` from a LinkedIn ``/jobs/view/`` slug.

    LinkedIn often doesn't render the visible card text for an automated
    browser (login wall / JS), but the URL slug is always present and contains
    the real job title + company, e.g. ``.../intern-talent-acquisition-at-air-
    india-443...`` -> ("intern talent acquisition", "air india").
    """
    path = url.split('/jobs/view/', 1)[-1].split('?', 1)[0]
    path = re.sub(r'-\d+$', '', path)  # drop the trailing numeric job id
    parts = path.split('-at-', 1)
    title = parts[0].replace('-', ' ').strip()
    company = parts[1].replace('-', ' ').strip() if len(parts) > 1 else ''
    return title, company


def parse_linkedin_cards(elements):
    """Turn LinkedIn ``div.base-card`` containers into opportunity dicts.

    Uses the visible card text when rendered, else falls back to the title and
    company encoded in the job URL slug. Tracking query params are stripped so
    re-scrapes deduplicate on the stable job URL.
    """
    results = []
    for card in elements or []:
        try:
            link_el = card.find_element(
                By.CSS_SELECTOR, 'a.base-card__full-link, a[href*="/jobs/view/"]')
            link = (link_el.get_attribute('href') or '').split('?', 1)[0]
        except Exception:
            continue
        if not link:
            continue
        title = _text(card, 'h3.base-search-card__title') or _text(card, '.job-card-container__link')
        company = _text(card, 'h4.base-search-card__subtitle')
        slug_title, slug_company = _linkedin_slug(link)
        if not title:
            title = slug_title
        if not company:
            company = slug_company
        if not title:
            continue
        results.append(_make_internship(title, link, company, source='LinkedIn'))
    return results


def parse_naukri_cards(elements):
    """Turn Naukri job title anchors into opportunity dicts."""
    results = []
    for element in elements or []:
        try:
            title = element.text.strip()
            link = element.get_attribute('href') or ''
        except Exception:
            continue
        if not title or not link:
            continue
        company = _company_near(element, ('.companyInfo .ellipsis', '.company-name'))
        results.append(_make_internship(title, link, company, source='Naukri'))
    return results
