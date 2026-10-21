from django.contrib import admin

from .models import (
    ApplicationLog, BotRun, EmailSettings, InternshipApplication, Notification, Opportunity,
    StudentProfile,
)


@admin.register(Opportunity)
class OpportunityAdmin(admin.ModelAdmin):
    list_display = ('title', 'opportunity_type', 'source', 'status',
                    'application_link', 'deadline', 'is_active', 'date_scraped')
    search_fields = ('title', 'description', 'eligibility_criteria', 'application_link', 'source')
    list_filter = ('opportunity_type', 'is_active', 'status', 'source')


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'full_name', 'institution', 'course', 'has_resume', 'is_active', 'created_at')
    search_fields = ('user__username', 'user__email', 'full_name', 'institution', 'course', 'skills')
    list_filter = ('is_active', 'preferred_opportunity_types')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('student', 'opportunity', 'channel', 'email_sent', 'is_read', 'sent_at')
    search_fields = ('student__user__username', 'opportunity__title')
    list_filter = ('channel', 'email_sent', 'is_read')


@admin.register(BotRun)
class BotRunAdmin(admin.ModelAdmin):
    list_display = ('source', 'status', 'records_found', 'records_saved',
                    'duplicates_skipped', 'errors', 'started_at', 'finished_at')
    list_filter = ('source', 'status')
    readonly_fields = [field.name for field in BotRun._meta.fields]


@admin.register(EmailSettings)
class EmailSettingsAdmin(admin.ModelAdmin):
    list_display = ('enabled', 'host', 'port', 'username', 'from_email', 'updated_at')
    list_display_links = ('host',)
    list_editable = ('enabled',)


class ApplicationLogInline(admin.TabularInline):
    model = ApplicationLog
    extra = 0
    readonly_fields = ('level', 'message', 'created_at')
    can_delete = False


@admin.register(InternshipApplication)
class InternshipApplicationAdmin(admin.ModelAdmin):
    list_display = ('internship', 'student', 'status', 'match_score', 'updated_at')
    list_filter = ('status', 'internship__source')
    # No bot token hash or per-student answers in the Django admin form.
    exclude = ('bot_token_hash', 'answers')
    inlines = [ApplicationLogInline]
