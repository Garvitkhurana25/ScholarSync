"""Upload the selected resume into a file input.

The resume itself is chosen backend-side (the profile resume, or the best file
on disk via the existing resume/CV-over-certificate heuristic in
``api.services.resume_source``) and handed to the bot as an absolute path.
"""
import os

from selenium.common.exceptions import WebDriverException

ALLOWED_EXTENSIONS = ('.pdf', '.docx')
MAX_BYTES = 5 * 1024 * 1024

REVEAL_JS = """
const el = arguments[0];
el.style.display = 'block'; el.style.visibility = 'visible'; el.style.opacity = 1;
el.style.width = '1px'; el.style.height = '1px'; el.style.position = 'fixed'; el.style.left = '0'; el.style.top = '0';
"""


class UploadError(Exception):
    pass


class ResumeUploader:
    def __init__(self, driver):
        self.driver = driver

    @staticmethod
    def validate(path):
        if not path or not os.path.isfile(path):
            raise UploadError('The selected resume file could not be found.')
        if os.path.splitext(path)[1].lower() not in ALLOWED_EXTENSIONS:
            raise UploadError('Only .pdf and .docx resumes can be uploaded.')
        if os.path.getsize(path) > MAX_BYTES:
            raise UploadError('The resume is larger than 5 MB.')
        return os.path.abspath(path)

    def upload(self, element, path):
        """Send ``path`` to the file input and confirm the browser accepted it."""
        path = self.validate(path)
        try:
            self.driver.execute_script(REVEAL_JS, element)  # hidden styled inputs
            element.send_keys(path)
            count = self.driver.execute_script('return arguments[0].files ? arguments[0].files.length : 0;', element)
        except WebDriverException as exc:
            raise UploadError(f'The browser could not attach the resume: {exc.msg or exc}') from exc
        if not count:
            raise UploadError('The website did not accept the resume file.')
        return os.path.basename(path)
