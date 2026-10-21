"""Chrome session management for the application bot.

The browser is **visible** by default so the student can watch (and take over
from) the automation. A dedicated Chrome profile directory is reused between
runs so sign-ins the student performs themselves persist; ScholarSync never
sees or stores those credentials.
"""
import tempfile
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options

PROFILE_DIR = Path(__file__).resolve().parent.parent / 'browser_profile'


class BrowserClosed(Exception):
    """The student (or the OS) closed the automation browser."""


class BrowserManager:
    def __init__(self, headless=False, profile_dir=None, page_load_timeout=45):
        self.headless = headless
        self.profile_dir = Path(profile_dir) if profile_dir else PROFILE_DIR
        self.page_load_timeout = page_load_timeout
        self.driver = None

    def _options(self, profile):
        options = Options()
        if self.headless:
            options.add_argument('--headless=new')
        else:
            options.add_argument('--start-maximized')
        options.add_argument(f'--user-data-dir={profile}')
        options.add_argument('--no-first-run')
        options.add_argument('--no-default-browser-check')
        options.add_argument('--window-size=1280,900')
        options.add_experimental_option('detach', False)
        return options

    def start(self):
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.driver = webdriver.Chrome(options=self._options(self.profile_dir))
        except WebDriverException:
            # Profile locked by another Chrome window: use a throwaway one.
            self.driver = webdriver.Chrome(options=self._options(tempfile.mkdtemp(prefix='scholarsync_')))
        self.driver.set_page_load_timeout(self.page_load_timeout)
        return self.driver

    def open(self, url):
        self.driver.get(url)
        self.wait_ready()

    def wait_ready(self, timeout=15):
        import time
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.driver.execute_script('return document.readyState') == 'complete':
                    return
            except WebDriverException:
                raise BrowserClosed()
            time.sleep(0.3)

    def is_alive(self):
        if self.driver is None:
            return False
        try:
            return bool(self.driver.window_handles)
        except WebDriverException:
            return False

    def close(self):
        if self.driver is not None:
            try:
                self.driver.quit()
            except WebDriverException:
                pass
            self.driver = None
