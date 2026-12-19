from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.utils import timezone
from django.urls import path, reverse
from django.utils.html import format_html

from .models import (
    ProviderProfile,
    ProviderServiceDocument,
    ProviderVerificationDocument,
    ProviderVerificationReview,
)


def protected_document_link(document_type, document_id):
    if document_id is None:
        return 'No document uploaded'

    return format_html(
        '<a href="{}" target="_blank" rel="noopener">Open document</a>',
        reverse(
            'provider_document_file',
            kwargs={'document_type': document_type, 'document_id': document_id},
        ),
    )


class ProviderServiceDocumentInline(admin.TabularInline):
    model = ProviderServiceDocument
    fields = (
        'service',
        'document_link',
        'status',
        'rejection_reason',
        'reviewed_by',
        'reviewed_at',
    )
    readonly_fields = ('service', 'document_link', 'reviewed_by', 'reviewed_at')
    extra = 0
    can_delete = False

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(
            status=ProviderServiceDocument.Status.DRAFT
        )

    @admin.display(description='Supporting document')
    def document_link(self, obj):
        return protected_document_link('service', obj.pk)


class ProviderVerificationDocumentInline(admin.TabularInline):
    model = ProviderVerificationDocument
    fields = ('document_type', 'document_link', 'uploaded_at')
    readonly_fields = fields
    extra = 0
    can_delete = False

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(
            provider__application_status=ProviderProfile.ApplicationStatus.DRAFT
        )

    @admin.display(description='Verification document')
    def document_link(self, obj):
        return protected_document_link('verification', obj.pk)


class ProviderVerificationReviewInline(admin.TabularInline):
    model = ProviderVerificationReview
    fields = ('service_name', 'status', 'comment', 'reviewer', 'created_at')
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ProviderProfile)
class ProviderProfileAdmin(admin.ModelAdmin):
    change_list_template = 'admin/servicers/providerprofile/change_list.html'
    list_display = (
        'user',
        'application_status',
        'professional_title',
        'application_submitted_at',
    )
    list_filter = ('application_status',)
    search_fields = (
        'user__username',
        'user__email',
        'professional_title',
    )
    ordering = ('-application_submitted_at', 'user__username')
    filter_horizontal = ('offered_services',)
    readonly_fields = (
        'application_submitted_at',
        'application_reviewed_at',
        'application_reviewed_by',
    )
    fieldsets = (
        ('Provider', {
            'fields': (
                'user',
                'professional_title',
                'bio',
                'years_experience',
                'skills',
                'service_area',
                'city',
                'profile_photo',
                'offered_services',
            ),
        }),
        ('Application review', {
            'fields': (
                'application_status',
                'application_rejection_reason',
                'application_submitted_at',
                'application_reviewed_at',
                'application_reviewed_by',
            ),
        }),
    )
    inlines = [
        ProviderServiceDocumentInline,
        ProviderVerificationDocumentInline,
        ProviderVerificationReviewInline,
    ]

    def get_queryset(self, request):
        queryset = super().get_queryset(request).filter(
            user__role='SERVICER',
            user__is_staff=False,
            user__is_superuser=False,
        ).select_related('user').prefetch_related(
            'offered_services', 'service_documents__service', 'verification_documents',
        )
        return queryset

    def get_urls(self):
        custom_urls = [
            path(
                '<int:object_id>/review/',
                self.admin_site.admin_view(self.review_application),
                name='servicers_providerprofile_review',
            ),
        ]
        return custom_urls + super().get_urls()

    def changelist_view(self, request, extra_context=None):
        if (
            request.method == 'GET'
            and 'application_status__exact' not in request.GET
            and request.GET.get('show') != 'all'
        ):
            query = request.GET.copy()
            query['application_status__exact'] = (
                ProviderProfile.ApplicationStatus.PENDING
            )
            return HttpResponseRedirect(f'{request.path}?{query.urlencode()}')

        context = dict(extra_context or {})
        context['title'] = 'Provider applications'
        return super().changelist_view(request, extra_context=context)

    @transaction.atomic
    def review_application(self, request, object_id):
        if request.method != 'POST':
            return HttpResponseNotAllowed(('POST',))

        profile = self.get_queryset(request).select_for_update().filter(pk=object_id).first()
        if profile is None:
            raise Http404
        if not self.has_change_permission(request, profile):
            raise PermissionDenied

        if profile.application_status != ProviderProfile.ApplicationStatus.PENDING:
            messages.error(request, 'Only pending applications can be reviewed here.')
            return HttpResponseRedirect(self._pending_changelist_url())

        decision = request.POST.get('decision')
        feedback = request.POST.get('feedback', '').strip()
        if decision == 'accept':
            status = ProviderProfile.ApplicationStatus.APPROVED
            feedback = ''
        elif decision == 'reject':
            status = ProviderProfile.ApplicationStatus.REJECTED
        elif decision == 'request_changes':
            status = ProviderProfile.ApplicationStatus.CHANGES_REQUESTED
        else:
            messages.error(request, 'Choose a valid application decision.')
            return HttpResponseRedirect(self._pending_changelist_url())

        if (
            status in (
                ProviderProfile.ApplicationStatus.REJECTED,
                ProviderProfile.ApplicationStatus.CHANGES_REQUESTED,
            )
            and not feedback
        ):
            messages.error(request, 'Feedback is required for this decision.')
            return HttpResponseRedirect(self._pending_changelist_url())

        profile.application_status = status
        profile.application_rejection_reason = feedback
        profile.full_clean()
        self.save_model(request, profile, form=None, change=True)

        decision_message = {
            ProviderProfile.ApplicationStatus.APPROVED: 'approved',
            ProviderProfile.ApplicationStatus.REJECTED: 'rejected',
            ProviderProfile.ApplicationStatus.CHANGES_REQUESTED: 'returned for changes',
        }[status]
        messages.success(
            request,
            f'{profile.user.get_username()} was {decision_message}.',
        )
        return HttpResponseRedirect(self._pending_changelist_url())

    @staticmethod
    def _pending_changelist_url():
        return (
            f"{reverse('admin:servicers_providerprofile_changelist')}"
            '?application_status__exact=PENDING'
        )

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        previous_review = None
        if change:
            previous_review = ProviderProfile.objects.values(
                'application_status',
                'application_rejection_reason',
            ).get(pk=obj.pk)
        review_comment = (
            obj.application_rejection_reason
            if obj.application_status in (
                ProviderProfile.ApplicationStatus.REJECTED,
                ProviderProfile.ApplicationStatus.CHANGES_REQUESTED,
            )
            else ''
        )
        review_changed = previous_review is not None and (
            previous_review['application_status'] != obj.application_status
            or previous_review['application_rejection_reason'] != review_comment
        )
        if review_changed:
            obj.application_reviewed_by = request.user
            obj.application_reviewed_at = timezone.now()
        if obj.application_status not in (
            ProviderProfile.ApplicationStatus.REJECTED,
            ProviderProfile.ApplicationStatus.CHANGES_REQUESTED,
        ):
            obj.application_rejection_reason = ''
        super().save_model(request, obj, form, change)

        obj.user.is_approved = (
            obj.application_status == ProviderProfile.ApplicationStatus.APPROVED
        )
        obj.user.save(update_fields=('is_approved',))

        if review_changed:
            ProviderVerificationReview.objects.create(
                profile=obj,
                status=obj.application_status,
                comment=review_comment,
                reviewer=request.user,
            )

        # The list action has no formsets. The detail page saves them below.
        if form is None and review_changed:
            self._approve_pending_documents(request, obj)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if 'application_status' in form.changed_data:
            self._approve_pending_documents(request, form.instance)

    def _approve_pending_documents(self, request, profile):
        if profile.application_status != ProviderProfile.ApplicationStatus.APPROVED:
            return
        pending = profile.service_documents.select_for_update().filter(
            status=ProviderServiceDocument.Status.PENDING,
            service__in=profile.offered_services.all(),
        )
        for document in pending:
            if not request.user.has_perm('servicers.change_providerservicedocument'):
                raise PermissionDenied
            document.status = ProviderServiceDocument.Status.APPROVED
            self._record_document_review(request, document)

    def save_formset(self, request, form, formset, change):
        original_reviews = {}
        if formset.model is ProviderServiceDocument:
            original_reviews = {
                document.pk: (document.status, document.rejection_reason)
                for document in formset.queryset
            }
        super().save_formset(request, form, formset, change)
        if formset.model is ProviderServiceDocument:
            for document in formset.queryset.select_related('provider'):
                old_review = original_reviews.get(document.pk)
                if old_review is not None and old_review != (
                    document.status,
                    document.rejection_reason,
                ):
                    self._record_document_review(request, document)

    def _record_document_review(self, request, document):
        if document.status != ProviderServiceDocument.Status.REJECTED:
            document.rejection_reason = ''
        document.reviewed_by = request.user
        document.reviewed_at = timezone.now()
        document.save(update_fields=(
            'status',
            'rejection_reason',
            'reviewed_by',
            'reviewed_at',
        ))
        if (
            document.status == ProviderServiceDocument.Status.APPROVED
            and document.service.is_provider_submitted
        ):
            document.service.is_active = True
            document.service.save(update_fields=('is_active',))
        ProviderVerificationReview.objects.create(
            profile=document.provider,
            service_document=document,
            service_name=document.service.name,
            status=document.status,
            comment=document.rejection_reason,
            reviewer=request.user,
        )


@admin.register(ProviderVerificationReview)
class ProviderVerificationReviewAdmin(admin.ModelAdmin):
    list_display = ('profile', 'service_name', 'status', 'reviewer', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('profile__user__username', 'comment')
    readonly_fields = (
        'profile',
        'service_document',
        'service_name',
        'status',
        'comment',
        'reviewer',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
