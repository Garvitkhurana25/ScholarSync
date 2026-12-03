from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import OpportunityViewSet
from .views_admin import (
    admin_bot_runs_view,
    admin_application_logs_view,
    admin_applications_view,
    admin_bots_run_view,
    admin_export_view,
    admin_notifications_view,
    admin_opportunities_view,
    admin_opportunity_detail_view,
    admin_settings_test_email_view,
    admin_settings_view,
    admin_stats_view,
    admin_user_detail_view,
    admin_users_view,
    admin_verify_links_view,
)
from .views_applications import (
    application_cancel_view,
    application_retry_view,
    application_screenshot_view,
    applications_start_view,
    application_detail_view,
    application_mark_submitted_view,
    application_prepare_view,
    application_resume_file_view,
    application_resume_view,
    application_review_view,
    application_start_view,
    application_submit_view,
    applications_view,
    internship_detail_view,
    internship_matches_view,
)
from .views_bot import bot_command_view, bot_context_view, bot_report_view
from .views_ingest import ingest_view
from .views_portal import (
    csrf_view,
    login_view,
    logout_view,
    mark_all_notifications_read,
    mark_notification_read,
    me_view,
    notifications_view,
    profile_view,
    register_view,
    resume_autofill_view,
    resume_fetch_bot_view,
    resume_source_view,
    resume_status_view,
    resume_upload_view,
)

router = DefaultRouter()
router.register(r'opportunities', OpportunityViewSet, basename='opportunity')

urlpatterns = [
    path('', include(router.urls)),
    # RPA data collection (cleaning + dedup + matching happen server-side)
    path('ingest/', ingest_view, name='ingest'),
    # Student portal (session auth)
    path('csrf/', csrf_view, name='csrf'),
    path('register/', register_view, name='register'),
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('me/', me_view, name='me'),
    path('profile/', profile_view, name='profile'),
    path('profile/resume/', resume_upload_view, name='profile-resume'),
    path('profile/resume/autofill/', resume_autofill_view, name='profile-resume-autofill'),
    path('profile/resume/source/', resume_source_view, name='profile-resume-source'),
    path('profile/resume/status/', resume_status_view, name='profile-resume-status'),
    path('profile/resume/run-bot/', resume_fetch_bot_view, name='profile-resume-run-bot'),
    path('notifications/', notifications_view, name='notifications'),
    path('notifications/<int:pk>/read/', mark_notification_read, name='notification-read'),
    path('notifications/read-all/', mark_all_notifications_read, name='notifications-read-all'),
    # Internship matching + application workflow (session auth, own data only)
    path('internships/matches/', internship_matches_view, name='internship-matches'),
    path('internships/<int:pk>/', internship_detail_view, name='internship-detail'),
    path('applications/', applications_view, name='applications'),
    path('applications/start/', applications_start_view, name='applications-start'),
    path('applications/<int:pk>/', application_detail_view, name='application-detail'),
    path('applications/<int:pk>/prepare/', application_prepare_view, name='application-prepare'),
    path('applications/<int:pk>/start-automation/', application_start_view, name='application-start'),
    path('applications/<int:pk>/review/', application_review_view, name='application-review'),
    path('applications/<int:pk>/submit/', application_submit_view, name='application-submit'),
    path('applications/<int:pk>/mark-submitted/', application_mark_submitted_view, name='application-mark-submitted'),
    path('applications/<int:pk>/retry/', application_retry_view, name='application-retry'),
    path('applications/<int:pk>/screenshots/<int:shot_id>/', application_screenshot_view, name='application-screenshot'),
    path('applications/<int:pk>/cancel/', application_cancel_view, name='application-cancel'),
    path('applications/<int:pk>/resume/', application_resume_view, name='application-resume'),
    path('applications/<int:pk>/resume/file/', application_resume_file_view, name='application-resume-file'),
    # Local automation runner only (bot-token auth, loopback only)
    path('bot/applications/<int:pk>/context/', bot_context_view, name='bot-context'),
    path('bot/applications/<int:pk>/command/', bot_command_view, name='bot-command'),
    path('bot/applications/<int:pk>/report/', bot_report_view, name='bot-report'),
    # Staff-only admin panel (separate from Django's /admin/ site).
    path('admin/stats/', admin_stats_view, name='admin-stats'),
    path('admin/bot-runs/', admin_bot_runs_view, name='admin-bot-runs'),
    path('admin/export/', admin_export_view, name='admin-export'),
    path('admin/applications/', admin_applications_view, name='admin-applications'),
    path('admin/applications/<int:pk>/logs/', admin_application_logs_view, name='admin-application-logs'),
    path('admin/bots/run/', admin_bots_run_view, name='admin-bots-run'),
    path('admin/opportunities/', admin_opportunities_view, name='admin-opportunities'),
    path('admin/opportunities/<int:pk>/', admin_opportunity_detail_view, name='admin-opportunity'),
    path('admin/verify-links/', admin_verify_links_view, name='admin-verify-links'),
    path('admin/notifications/', admin_notifications_view, name='admin-notifications'),
    path('admin/users/', admin_users_view, name='admin-users'),
    path('admin/users/<int:pk>/', admin_user_detail_view, name='admin-user'),
    path('admin/settings/', admin_settings_view, name='admin-settings'),
    path('admin/settings/test-email/', admin_settings_test_email_view, name='admin-settings-test-email'),
]
