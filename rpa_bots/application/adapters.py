"""Site-specific application bots and the factory that picks one.

Only adapters that are realistic for this project are provided:

* **Internshala** - the listing page has an "Apply now" button that *opens* the
  application form (cover letter / questions); the adapter clicks it and the
  generic flow takes over. Selectors are best-effort (not verified against the
  live site from the development environment) and the text fallback is used
  when they miss.
* **Naukri** - its "Apply" button submits immediately using the student's
  Naukri profile, which would bypass the review step. The adapter therefore
  never clicks it: it only proceeds when a real form is already on the page.

LinkedIn (Easy Apply forbids automation) and Indeed (cross-origin Indeed Apply
frames behind bot protection) deliberately get no adapter: they use the generic
bot, which stops at any challenge and otherwise fails with a clear message.
Add a new site by subclassing ``ApplicationBot`` and registering it in
``ADAPTERS`` (see docs/APPLICATIONS.md).
"""
from urllib.parse import urlparse

from selenium.webdriver.common.by import By

from .application_bot import ApplicationBot, AutomationFailure


class GenericApplicationBot(ApplicationBot):
    site = 'generic'


class InternshalaApplicationBot(ApplicationBot):
    site = 'internshala'
    entry_selectors = ('#easy_apply_button', '#top_easy_apply_button', 'button.apply_now_button',
                       '.apply_now_button')
    entry_texts = ('apply now',)

    def before_detect(self):
        """Click the button that opens the form (it never submits)."""
        button = self._find_entry_button()
        if button is None:
            self.logger.info('No separate "Apply now" button found; using the page as-is')
            return
        self.logger.info('Opening the application form')
        self.driver.execute_script('arguments[0].scrollIntoView({block:"center"});', button)
        button.click()
        self._wait_ready()

    def _find_entry_button(self):
        for selector in self.entry_selectors:
            for el in self.driver.find_elements(By.CSS_SELECTOR, selector):
                if el.is_displayed():
                    return el
        for text in self.entry_texts:
            xpath = ("//*[self::button or self::a][normalize-space(translate(., "
                     "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'))='%s']" % text)
            for el in self.driver.find_elements(By.XPATH, xpath):
                if el.is_displayed():
                    return el
        return None


class NaukriApplicationBot(ApplicationBot):
    site = 'naukri'

    def detect_form(self):
        try:
            return super().detect_form()
        except AutomationFailure:
            raise AutomationFailure(
                'Naukri applies in one click using your Naukri profile, which would skip your review, '
                'so ScholarSync does not press it. Open the listing in the browser and apply there yourself.')


class PublicFormBot(ApplicationBot):
    """Base for one-click sites: public forms with no login / CAPTCHA / OTP.

    Everything is generic (labels, placeholders, aria-labels, names, ids);
    subclasses exist so a site can later override a hook - e.g. ``before_detect``
    to open a "Apply" panel - without touching the shared flow."""
    site = 'public_form'


class AcmeCareersBot(PublicFormBot):
    site = 'acme_careers'


class NorthwindJobsBot(PublicFormBot):
    site = 'northwind_jobs'      # hidden styled file input, dropdown qualification


class GlobexInternsBot(PublicFormBot):
    site = 'globex_interns'      # placeholder-only fields, required Yes/No radio


class SecureCorpBot(PublicFormBot):
    site = 'securecorp_demo'     # shows a CAPTCHA: the flow stops with BLOCKED


# Keys match settings.SUPPORTED_APPLICATION_SITES. Register new sites here.
SITE_BOTS = {
    'acme_careers': AcmeCareersBot,
    'northwind_jobs': NorthwindJobsBot,
    'globex_interns': GlobexInternsBot,
    'securecorp_demo': SecureCorpBot,
}

ADAPTERS = {
    'internshala.com': InternshalaApplicationBot,
    'naukri.com': NaukriApplicationBot,
}


def bot_for(context):
    """Pick the bot: by supported-site key, else by the URL's host (generic otherwise)."""
    if context.get('site') in SITE_BOTS:
        return SITE_BOTS[context['site']]
    host = (urlparse(context.get('application_url', '')).hostname or '').lower()
    for domain, cls in ADAPTERS.items():
        if host == domain or host.endswith('.' + domain):
            return cls
    return GenericApplicationBot
