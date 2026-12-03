from rest_framework import serializers
from .models import (
    ApplicationField, ApplicationScreenshot, ApplicationLog, InternshipApplication, Notification, Opportunity, StudentProfile,
)


class OpportunitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Opportunity
        fields = '__all__'
        read_only_fields = ('id', 'date_scraped')


class StudentProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', required=False)

    class Meta:
        model = StudentProfile
        fields = ('id', 'email', 'full_name', 'institution', 'course', 'skills',
                  'preferred_opportunity_types', 'resume', 'resume_text',
                  'resume_keywords', 'resume_processed_at', 'resume_folder',
                  'extra_resume_folders', 'resume_source_path', 'resume_source_modified',
                  'phone', 'location', 'graduation_year', 'github', 'linkedin', 'portfolio',
                  'application_answers', 'auto_apply_enabled', 'require_confirmation',
                  'is_active', 'created_at')
        read_only_fields = ('id', 'resume', 'resume_text', 'resume_processed_at',
                            'resume_source_path', 'resume_source_modified',
                            'is_active', 'created_at')

    def update(self, instance, validated_data):
        email = validated_data.pop('user', {}).pop('email', None)
        if email is not None:
            instance.user.email = email
            instance.user.save(update_fields=['email'])
        return super().update(instance, validated_data)


class NotificationSerializer(serializers.ModelSerializer):
    opportunity = OpportunitySerializer(read_only=True)

    class Meta:
        model = Notification
        fields = ('id', 'opportunity', 'channel', 'email_sent', 'is_read', 'sent_at', 'created_at')
        read_only_fields = fields


class ApplicationFieldSerializer(serializers.ModelSerializer):
    needs_attention = serializers.BooleanField(read_only=True)
    effective_value = serializers.CharField(read_only=True)

    class Meta:
        model = ApplicationField
        fields = ('key', 'field_name', 'label', 'field_type', 'mapped_to', 'question_key',
                  'value', 'user_value', 'effective_value', 'confidence', 'required',
                  'requires_review', 'reviewed', 'needs_attention', 'filled', 'options',
                  'review_reason')
        read_only_fields = fields


class ApplicationLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationLog
        fields = ('id', 'level', 'message', 'created_at')
        read_only_fields = fields


def application_steps(application, candidate_missing):
    """Progress stepper: Internship, Resume, Profile, Form, Review, Submit."""
    status = application.status
    attention = sum(1 for f in application.fields.all() if f.needs_attention)
    done = {
        'internship': True,
        'resume': bool(application.resume_path),
        'profile': not candidate_missing,
        'form': application.form_detected,
        'review': status in ('ready', 'submitted'),
        'submit': status == 'submitted',
    }
    labels = [('internship', 'Internship Selected'), ('resume', 'Resume Selected'),
              ('profile', 'Profile Loaded'), ('form', 'Form Detected'),
              ('review', 'Review'), ('submit', 'Submit')]
    steps, current_set = [], False
    for key, label in labels:
        if done[key]:
            state = 'done'
        elif not current_set:
            state, current_set = 'current', True
        else:
            state = 'pending'
        steps.append({'key': key, 'label': label, 'state': state})
    if status == 'needs_review' and attention:
        for step in steps:
            if step['key'] == 'review':
                step['state'] = 'current'
    return steps


def serialize_application(application, detail=True):
    """Student-facing application payload (never includes tokens or paths)."""
    from api.services import applications as svc
    from api.services.candidate import build_candidate, missing_profile_fields
    from api.services.application_sites import site_label
    from api.services.internship_meta import describe

    meta = describe(application.internship)
    counts = svc.field_counts(application)
    payload = {
        'id': application.pk,
        'status': application.status,
        'internship': {k: meta[k] for k in ('id', 'title', 'company', 'location', 'work_mode',
                                            'source', 'application_url')},
        'match_score': application.match_score,
        'website': application.website,
        'website_label': site_label(application.website) if application.website else
        (application.internship.source or '').title(),
        'auto': bool(application.website),
        'queued': bool(application.queued_at),
        'resume_name': application.resume_name,
        'confirmation_message': application.confirmation_message,
        'counts': counts,
        'error_message': application.error_message,
        'current_step': application.current_step,
        'progress': application.progress,
        'created_at': application.created_at,
        'updated_at': application.updated_at,
        'started_at': application.started_at,
        'submitted_at': application.submitted_at,
    }
    if not detail:
        return payload

    candidate = build_candidate(application.student)
    missing = missing_profile_fields(candidate)
    payload.update({
        'internship': meta,
        'match': application.match_detail or {},
        'resume': {
            'name': application.resume_name,
            'source': application.resume_source,
            'selected': svc.resume_is_usable(application),
            'uploaded': application.resume_uploaded,
        },
        'candidate': candidate,
        'missing_profile_fields': missing,
        'answers': svc.merged_answers(application),
        'fields': ApplicationFieldSerializer(application.fields.all(), many=True).data,
        'logs': ApplicationLogSerializer(application.logs.all(), many=True).data,
        'steps': application_steps(application, missing),
        'browser_alive': svc.runner_alive(application),
        'form_detected': application.form_detected,
        'reviewed_at': application.reviewed_at,
        'submit_requested_at': application.submit_requested_at,
        'can_submit': (application.status == 'ready' and counts['needs_review'] == 0
                       and svc.runner_alive(application)),
        'auto_submit': application.auto_submit,
        'attempts': application.attempts,
        'generated_answers': application.generated_answers,
        'submission_snapshot': application.submission_snapshot,
        'screenshots': [{'id': s.pk, 'stage': s.stage, 'attempt': s.attempt,
                         'url': f'/api/applications/{application.pk}/screenshots/{s.pk}/'}
                        for s in application.screenshots.all()],
    })
    return payload
