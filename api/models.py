from django.conf import settings
from django.db import models
from django.utils import timezone


class Opportunity(models.Model):
    OPPORTUNITY_TYPES = (
        ('Scholarship', 'Scholarship'),
        ('Internship', 'Internship'),
    )

    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('rejected', 'Rejected'),
    )

    title = models.CharField(max_length=255)
    opportunity_type = models.CharField(max_length=20, choices=OPPORTUNITY_TYPES)
    description = models.TextField()
    eligibility_criteria = models.TextField(blank=True, null=True)
    application_link = models.URLField(max_length=500, unique=True)
    deadline = models.DateField(blank=True, null=True)
    source = models.CharField(max_length=50, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    date_scraped = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Opportunity'
        verbose_name_plural = 'Opportunities'

    def __str__(self):
        return f"{self.title} - {self.opportunity_type}"


class StudentProfile(models.Model):
    OPPORTUNITY_TYPES = Opportunity.OPPORTUNITY_TYPES

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    full_name = models.CharField(max_length=255, blank=True, default='')
    institution = models.CharField(max_length=255, blank=True, default='')
    course = models.CharField(max_length=255, blank=True, default='')
    skills = models.TextField(
        blank=True, default='',
        help_text='Comma or space separated keywords, e.g. data science, marketing, java',
    )
    preferred_opportunity_types = models.CharField(
        max_length=100, blank=True, default='',
        help_text='Comma separated choices: Scholarship, Internship',
    )
    is_active = models.BooleanField(default=True)
    resume = models.FileField(
        upload_to='resumes/', blank=True, null=True,
        help_text='Optional resume (.pdf or .docx) used for keyword matching.',
    )
    resume_text = models.TextField(
        blank=True, default='',
        help_text='Pre-processed text extracted from the uploaded resume.',
    )
    resume_keywords = models.JSONField(
        default=list, blank=True,
        help_text='Editable keyword list extracted from the resume; drives matching.',
    )
    resume_processed_at = models.DateTimeField(blank=True, null=True)
    # Resume source folders: the RPA bot looks here for the newest .pdf/.docx.
    # resume_folder is the primary path (e.g. the Desktop); extra_resume_folders
    # holds any additional paths the user wants the bot to scan too.
    resume_folder = models.CharField(
        max_length=500, blank=True, default='',
        help_text='Primary folder to scan for the resume, e.g. the Desktop.',
    )
    extra_resume_folders = models.JSONField(
        default=list, blank=True,
        help_text='Additional folders to scan for the resume.',
    )
    # Last file the bot fetched from disk, so a cheap mtime comparison can tell
    # the Profile page "a newer resume is available" without reading the file.
    resume_source_path = models.CharField(
        max_length=500, blank=True, default='',
        help_text='Absolute path of the resume last fetched from disk.',
    )
    resume_source_modified = models.DateTimeField(
        blank=True, null=True,
        help_text='Modification time of the resume last fetched from disk.',
    )
    # Details used to prefill internship application forms. University and
    # degree reuse ``institution`` and ``course`` above.
    phone = models.CharField(max_length=30, blank=True, default='')
    location = models.CharField(max_length=255, blank=True, default='')
    graduation_year = models.CharField(max_length=4, blank=True, default='')
    github = models.URLField(max_length=300, blank=True, default='')
    linkedin = models.URLField(max_length=300, blank=True, default='')
    portfolio = models.URLField(max_length=300, blank=True, default='')
    # One-click "Apply Automatically" controls.
    auto_apply_enabled = models.BooleanField(
        default=True, help_text='Master switch for one-click automatic applications.')
    require_confirmation = models.BooleanField(
        default=True, help_text='When on, the form is filled but you must approve the final submit.')
    application_answers = models.JSONField(
        default=dict, blank=True,
        help_text='Student-written answers to common application questions '
                  '(why_hire, expected_stipend, ...). Never auto-generated.',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Student Profile'
        verbose_name_plural = 'Student Profiles'

    def __str__(self):
        return self.full_name or self.user.username

    def preferred_type_list(self):
        # Normalize to lowercase so matching is case-insensitive (users may
        # type "internship", "INTERNSHIP", etc.; opportunity types are stored
        # in Title Case).
        return [t.strip().lower() for t in self.preferred_opportunity_types.split(',') if t.strip()]

    def has_resume(self):
        return bool(self.resume and self.resume.name)


class Notification(models.Model):
    CHANNEL_CHOICES = (
        ('email', 'Email'),
        ('dashboard', 'Dashboard'),
        ('both', 'Email + Dashboard'),
    )

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name='notifications')
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name='notifications')
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default='both')
    email_sent = models.BooleanField(default=False)
    is_read = models.BooleanField(default=False)
    sent_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Notification'
        # Newest alerts first; a resume re-upload bumps sent_at so the fresh
        # alert lands on top.
        ordering = ['-sent_at', '-id']
        verbose_name_plural = 'Notifications'
        unique_together = ('student', 'opportunity')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.student} <- {self.opportunity.title}"


class BotRun(models.Model):
    STATUS_CHOICES = (
        ('running', 'Running'),
        ('success', 'Success'),
        ('partial', 'Partial'),
        ('failed', 'Failed'),
    )

    source = models.CharField(max_length=50)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(blank=True, null=True)
    records_found = models.PositiveIntegerField(default=0)
    records_saved = models.PositiveIntegerField(default=0)
    duplicates_skipped = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='running')

    class Meta:
        verbose_name = 'Bot Run'
        verbose_name_plural = 'Bot Runs'
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.source} @ {self.started_at:%Y-%m-%d %H:%M} ({self.status})"


class EmailSettings(models.Model):
    """Singleton row: admin-configurable SMTP settings for alert emails.

    When ``enabled`` + ``username`` are set, match-alert emails go through this
    SMTP config; otherwise Django falls back to its settings/env/console
    backend. The password is stored as plaintext - acceptable for this local
    dev tool, but worth revisiting before production.
    """

    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=255, default='smtp.gmail.com')
    port = models.PositiveIntegerField(default=587)
    use_tls = models.BooleanField(default=True)
    username = models.CharField(max_length=255, blank=True, default='')
    password = models.CharField(max_length=255, blank=True, default='')
    from_email = models.CharField(max_length=255, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Email Settings'
        verbose_name_plural = 'Email Settings'

    def __str__(self):
        return f'Email settings {"(enabled)" if self.enabled else "(disabled)"}'

    @classmethod
    def load(cls):
        """Return the singleton row, or None when it has never been created."""
        return cls.objects.first()


class InternshipApplication(models.Model):
    """One student's application workflow for one internship.

    Unique per (student, internship): starting an application twice returns the
    existing row. The browser automation fills the form but the final submit
    only happens after the student explicitly approves (see
    ``api.services.applications``).
    """

    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('preparing', 'Preparing'),
        ('needs_review', 'Needs Review'),
        ('ready', 'Ready'),
        ('submitted', 'Submitted'),
        ('failed', 'Failed'),
        ('blocked', 'Blocked'),
        ('withdrawn', 'Withdrawn'),
    )

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name='applications')
    internship = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name='applications')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    match_score = models.FloatField(default=0)
    match_detail = models.JSONField(default=dict, blank=True)
    application_url = models.URLField(max_length=500)

    # The resume is a snapshot of the file the bot will upload; there is no
    # separate Resume model (the profile owns the uploaded one).
    resume_source = models.CharField(max_length=20, blank=True, default='')  # 'profile' | 'disk'
    resume_path = models.CharField(max_length=500, blank=True, default='')
    resume_name = models.CharField(max_length=255, blank=True, default='')

    # Per-application answers to questions (keyed like profile.application_answers).
    answers = models.JSONField(default=dict, blank=True)
    # Answers composed from the profile/resume (never invented) and stored before submit.
    generated_answers = models.JSONField(default=dict, blank=True)
    # What was actually submitted: {field label: value}, saved when the site confirms.
    submission_snapshot = models.JSONField(default=dict, blank=True)

    # One-click automatic apply.
    website = models.CharField(max_length=50, blank=True, default='')   # key in SUPPORTED_APPLICATION_SITES
    auto_submit = models.BooleanField(default=False)   # confirmation not required for this run
    attempts = models.PositiveSmallIntegerField(default=0)
    queued_at = models.DateTimeField(null=True, blank=True)
    confirmation_message = models.CharField(max_length=500, blank=True, default='')

    # Automation progress, shown live in the workspace.
    current_step = models.CharField(max_length=255, blank=True, default='')
    progress = models.PositiveSmallIntegerField(default=0)
    form_detected = models.BooleanField(default=False)
    resume_uploaded = models.BooleanField(default=False)
    error_message = models.TextField(blank=True, default='')

    # Runner coordination. The token is stored only as a hash and is never
    # serialised; the runner receives the raw value through its environment.
    bot_token_hash = models.CharField(max_length=64, blank=True, default='')
    pending_command = models.CharField(max_length=20, blank=True, default='')
    runner_heartbeat = models.DateTimeField(null=True, blank=True)

    reviewed_at = models.DateTimeField(null=True, blank=True)
    submit_requested_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Internship Application'
        ordering = ['-updated_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['student', 'internship'], name='unique_application_per_internship'),
        ]

    def __str__(self):
        return f'{self.student} -> {self.internship.title} ({self.status})'


class ApplicationField(models.Model):
    """A form field detected on the application page, and how it was handled."""

    application = models.ForeignKey(InternshipApplication, on_delete=models.CASCADE, related_name='fields')
    key = models.CharField(max_length=120)
    field_name = models.CharField(max_length=255, blank=True, default='')
    label = models.CharField(max_length=500, blank=True, default='')
    field_type = models.CharField(max_length=30, blank=True, default='text')
    mapped_to = models.CharField(max_length=60, null=True, blank=True)
    question_key = models.CharField(max_length=40, blank=True, default='')
    value = models.TextField(blank=True, default='')       # what the bot filled / suggested
    user_value = models.TextField(blank=True, default='')  # what the student entered on review
    confidence = models.FloatField(default=0)
    required = models.BooleanField(default=False)
    requires_review = models.BooleanField(default=False)
    reviewed = models.BooleanField(default=False)
    filled = models.BooleanField(default=False)
    options = models.JSONField(default=list, blank=True)
    review_reason = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['application', 'key'], name='unique_field_key_per_application'),
        ]

    @property
    def effective_value(self):
        return self.user_value or self.value

    @property
    def needs_attention(self):
        return self.requires_review and not self.reviewed

    def __str__(self):
        return f'{self.key} ({self.mapped_to or "unmapped"})'


class ApplicationLog(models.Model):
    """Activity log for an application. Messages never contain field values."""

    LEVELS = (('info', 'Info'), ('warning', 'Warning'), ('error', 'Error'))

    application = models.ForeignKey(InternshipApplication, on_delete=models.CASCADE, related_name='logs')
    level = models.CharField(max_length=10, choices=LEVELS, default='info')
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f'{self.created_at:%H:%M:%S} {self.message}'


class ApplicationScreenshot(models.Model):
    """A screenshot taken by the bot at a stage of one application attempt."""

    application = models.ForeignKey(InternshipApplication, on_delete=models.CASCADE, related_name='screenshots')
    attempt = models.PositiveSmallIntegerField(default=1)
    stage = models.CharField(max_length=40)          # before_form | form_filled | submission_result | error
    filename = models.CharField(max_length=200)      # inside the application's screenshot folder
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f'{self.application_id} #{self.attempt} {self.stage}'
