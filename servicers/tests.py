from datetime import timedelta
from decimal import Decimal
import uuid

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.admin.sites import AdminSite
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from customers.models import Payment, ServiceRequest
from notifications.models import Notification
from services.models import Category, ServiceListing
from servicers.admin import ProviderProfileAdmin
from servicers.forms import ProviderProfileForm
from servicers.models import (
    ProviderProfile,
    ProviderServiceDocument,
    ProviderVerificationReview,
)
from users.models import User


class ProviderDashboardNavigationTests(TestCase):
    def test_dashboard_has_application_status_and_no_removed_workflows(self):
        provider = User.objects.create_user(
            username='dashboard-provider',
            password='test-password',
            role='SERVICER',
            is_approved=False,
        )
        self.client.force_login(provider)

        response = self.client.get(reverse('servicer_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dashboard-Provider's Dashboard")
        self.assertContains(response, 'Provider application: Draft')
        self.assertNotContains(response, 'Quick Access')
        self.assertNotContains(response, 'Find New Jobs')
        self.assertNotContains(response, 'Available Jobs')
        self.assertNotContains(response, 'My Portfolio')
        self.assertNotContains(response, 'accountDropdown')
        self.assertContains(response, 'notificationDropdown')
        self.assertContains(response, 'notification-count')
        self.assertContains(response, 'notification-list')
        self.assertContains(response, 'provider-main-toolbar')
        self.assertContains(response, 'Manage Bookings')
        self.assertNotContains(response, 'Assigned Jobs')
        self.assertContains(response, 'Log out')
        self.assertContains(response, 'Welcome back, Dashboard-Provider!')
        self.assertNotContains(response, 'href="/about/"')
        self.assertNotContains(response, 'href="/contact/"')
        self.assertContains(response, 'Connecting customers with service providers for everyday home needs.')
        self.assertEqual(self.client.get('/servicers/open-requests/').status_code, 404)
        self.assertEqual(self.client.get('/servicers/portfolio/').status_code, 404)

        profile_response = self.client.get(reverse('edit_provider_profile'))
        self.assertEqual(profile_response.status_code, 200)
        self.assertNotContains(profile_response, 'accountDropdown')
        self.assertContains(profile_response, 'notificationDropdown')
        self.assertNotContains(profile_response, 'href="/about/"')
        self.assertNotContains(profile_response, 'href="/contact/"')
        self.assertNotContains(profile_response, 'Optional identity document')

    def test_unapproved_provider_stays_on_manage_bookings_with_one_notice(self):
        provider = User.objects.create_user(
            username='pending-booking-provider',
            password='test-password',
            role='SERVICER',
        )
        self.client.force_login(provider)

        response = self.client.get(reverse('provider_jobs'))
        notice = 'Your application must be approved before managing bookings.'

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Manage Bookings')
        self.assertEqual(response.content.decode().count(notice), 1)
        self.assertNotContains(response, 'My Provider Profile')
        self.assertNotContains(response, "You don't have any bookings yet.")

    def test_approved_provider_manage_bookings_has_no_approval_notice(self):
        provider = User.objects.create_user(
            username='approved-booking-provider',
            password='test-password',
            role='SERVICER',
        )
        ProviderProfile.objects.create(
            user=provider,
            application_status=ProviderProfile.ApplicationStatus.APPROVED,
        )
        self.client.force_login(provider)

        response = self.client.get(reverse('provider_jobs'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Manage Bookings')
        self.assertNotContains(
            response,
            'Your application must be approved before managing bookings.',
        )
        self.assertContains(response, "You don't have any bookings yet.")

    def test_public_home_keeps_public_navigation(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'href="/about/"')
        self.assertContains(response, 'href="/contact/"')


class ProviderApplicationWorkflowTests(TestCase):
    def setUp(self):
        self.provider = User.objects.create_user(
            username='application-provider',
            password='test-password',
            role='SERVICER',
        )
        self.other_provider = User.objects.create_user(
            username='other-application-provider',
            password='test-password',
            role='SERVICER',
        )
        category = Category.objects.create(name='Application test category')
        self.services = [
            ServiceListing.objects.create(
                category=category,
                name=f'Application service {index}',
                description='Application test description',
            )
            for index in (1, 2)
        ]
        self.profile = ProviderProfile.objects.create(user=self.provider)
        self.client.force_login(self.provider)

    def tearDown(self):
        for document in ProviderServiceDocument.objects.all():
            document.document.delete(save=False)
        super().tearDown()

    def test_admin_can_open_provider_application_without_uploaded_documents(self):
        administrator = User.objects.create_superuser(
            username='empty-application-admin',
            email='empty-application-admin@example.com',
            password='test-password',
        )
        self.client.force_login(administrator)

        response = self.client.get(
            reverse(
                'admin:servicers_providerprofile_change',
                args=(self.profile.pk,),
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotContains(response, 'Business details')
        self.assertNotContains(response, 'name="company_name"')

    def test_application_list_defaults_to_pending_and_summarizes_submissions(self):
        administrator = User.objects.create_superuser(
            username='application-list-admin',
            email='application-list-admin@example.com',
            password='test-password',
        )
        self.profile.application_status = ProviderProfile.ApplicationStatus.PENDING
        self.profile.application_submitted_at = timezone.now()
        self.profile.save(update_fields=(
            'application_status',
            'application_submitted_at',
        ))
        ProviderProfile.objects.create(
            user=self.other_provider,
            application_status=ProviderProfile.ApplicationStatus.APPROVED,
        )
        draft_provider = User.objects.create_user(
            username='draft-application-provider',
            password='test-password',
            role='SERVICER',
        )
        ProviderProfile.objects.create(user=draft_provider)
        self.client.force_login(administrator)

        list_url = reverse('admin:servicers_providerprofile_changelist')
        for service, filename in zip(self.services, ('proof.pdf', 'proof.jpg')):
            self.profile.service_documents.create(service=service, document=filename, status='PENDING')
        initial_response = self.client.get(list_url)
        self.assertRedirects(
            initial_response,
            f'{list_url}?application_status__exact=PENDING',
            fetch_redirect_response=False,
        )

        response = self.client.get(
            list_url,
            {'application_status__exact': 'PENDING'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<title>Provider applications | KaamSathi Admin Portal</title>')
        self.assertContains(response, 'Provider applications')
        self.assertContains(response, 'application-provider')
        self.assertContains(response, 'Accept')
        self.assertContains(response, 'Reject')
        self.assertContains(response, 'Give Feedback / Request Changes')
        self.assertNotContains(response, '<dt>Business</dt>')
        self.assertContains(response, 'View full application and documents')
        self.assertContains(response, '<iframe src=')
        self.assertContains(response, '<img src="{}'.format(reverse(
            'provider_document_file', args=('service', self.profile.service_documents.get(document='proof.jpg').pk),
        )))
        self.assertNotContains(response, 'View supporting document')
        self.assertContains(response, 'value="accept" formnovalidate')
        self.assertNotContains(response, 'Change provider profile')
        self.assertNotContains(response, 'Provider Profile - application-provider')
        self.assertNotContains(response, 'other-application-provider')

        approved_response = self.client.get(
            list_url,
            {'application_status__exact': 'APPROVED'},
        )
        self.assertContains(approved_response, 'other-application-provider')

        drafts_response = self.client.get(
            list_url,
            {'application_status__exact': 'DRAFT'},
        )
        self.assertContains(drafts_response, 'draft-application-provider')
        self.assertContains(drafts_response, 'has not been submitted')
        self.assertNotContains(drafts_response, 'Accept')

    def test_provider_schedule_is_independent_of_application_review(self):
        self.profile.application_status = 'APPROVED'
        self.profile.save()
        url = reverse('edit_provider_profile')
        data = dict(action='save_availability', working_days=['Monday', 'Friday'],
                    working_start_time='09:00', working_end_time='08:00')
        self.assertContains(self.client.post(url, data), 'End time must be later')
        data['working_end_time'] = '17:00'
        self.assertRedirects(self.client.post(url, data), reverse('provider_profile'))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.application_status, 'APPROVED')
        self.assertEqual(self.profile.working_days, data['working_days'])
        self.assertContains(self.client.get(url), 'value="17:00"')
        self.client.post(url, {'action': 'save_availability'})
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.working_days, [])
        self.assertIsNone(self.profile.working_start_time)

    def test_admin_can_accept_pending_application_from_list(self):
        self.profile.offered_services.add(*self.services)
        pending, rejected = [
            ProviderServiceDocument.objects.create(
                provider=self.profile, service=service, status=status,
                document='test.pdf', rejection_reason='Missing page' if status == 'REJECTED' else '',
            )
            for service, status in zip(self.services, ['PENDING', 'REJECTED'])
        ]
        administrator = User.objects.create_superuser(
            username='accept-application-admin',
            email='accept-application-admin@example.com',
            password='test-password',
        )
        self.profile.application_status = ProviderProfile.ApplicationStatus.PENDING
        self.profile.save(update_fields=('application_status',))
        self.client.force_login(administrator)

        response = self.client.post(
            reverse(
                'admin:servicers_providerprofile_review',
                args=(self.profile.pk,),
            ),
            {'decision': 'accept'},
        )

        self.assertRedirects(
            response,
            f"{reverse('admin:servicers_providerprofile_changelist')}"
            '?application_status__exact=PENDING',
            fetch_redirect_response=False,
        )
        self.profile.refresh_from_db()
        self.provider.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.APPROVED,
        )
        pending.refresh_from_db()
        rejected.refresh_from_db()
        self.assertEqual(pending.status, 'APPROVED')
        self.assertEqual(pending.reviewed_by, administrator)
        self.assertEqual(rejected.status, 'REJECTED')
        self.assertTrue(self.provider.is_approved)
        self.assertTrue(
            ProviderVerificationReview.objects.filter(
                profile=self.profile,
                status=ProviderProfile.ApplicationStatus.APPROVED,
                reviewer=administrator,
            ).exists()
        )

    def test_admin_can_reject_pending_application_with_feedback(self):
        administrator = User.objects.create_superuser(
            username='reject-application-admin',
            email='reject-application-admin@example.com',
            password='test-password',
        )
        self.profile.application_status = ProviderProfile.ApplicationStatus.PENDING
        self.profile.save(update_fields=('application_status',))
        self.client.force_login(administrator)

        response = self.client.post(
            reverse(
                'admin:servicers_providerprofile_review',
                args=(self.profile.pk,),
            ),
            {
                'decision': 'reject',
                'feedback': 'The submitted documents do not meet the requirements.',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.REJECTED,
        )
        self.assertEqual(
            self.profile.application_rejection_reason,
            'The submitted documents do not meet the requirements.',
        )

    def test_admin_cannot_reject_or_request_changes_without_feedback(self):
        administrator = User.objects.create_superuser(
            username='missing-feedback-admin',
            email='missing-feedback-admin@example.com',
            password='test-password',
        )
        self.profile.application_status = ProviderProfile.ApplicationStatus.PENDING
        self.profile.save(update_fields=('application_status',))
        self.client.force_login(administrator)

        response = self.client.post(
            reverse(
                'admin:servicers_providerprofile_review',
                args=(self.profile.pk,),
            ),
            {'decision': 'request_changes', 'feedback': '   '},
        )

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.PENDING,
        )
        self.assertFalse(
            ProviderVerificationReview.objects.filter(
                profile=self.profile,
                status=ProviderProfile.ApplicationStatus.CHANGES_REQUESTED,
            ).exists()
        )

    def test_admin_can_request_changes_and_provider_can_resubmit(self):
        administrator = User.objects.create_superuser(
            username='request-changes-admin',
            email='request-changes-admin@example.com',
            password='test-password',
        )
        self.profile.application_status = ProviderProfile.ApplicationStatus.PENDING
        self.profile.save(update_fields=('application_status',))
        self.client.force_login(administrator)

        response = self.client.post(
            reverse(
                'admin:servicers_providerprofile_review',
                args=(self.profile.pk,),
            ),
            {
                'decision': 'request_changes',
                'feedback': 'Please add the service qualification document.',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.CHANGES_REQUESTED,
        )
        self.assertEqual(
            self.profile.application_rejection_reason,
            'Please add the service qualification document.',
        )

        self.client.force_login(self.provider)
        profile_response = self.client.get(reverse('provider_profile'))
        self.assertContains(profile_response, 'Update requested changes')
        self.assertContains(
            profile_response,
            'Please add the service qualification document.',
        )
        resubmit_response = self.client.post(
            reverse('edit_provider_profile'),
            self.submission_data(self.services[:1]),
        )
        self.assertRedirects(resubmit_response, reverse('provider_profile'))
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.PENDING,
        )
        self.assertEqual(self.profile.application_rejection_reason, '')

    def submission_data(self, services, include_documents=True):
        data = {
            'action': 'submit_application',
            'full_name': 'Application Provider',
            'email': 'provider@example.com',
            'phone_number': '9800000000',
            'location_address': '10 Test Street',
            'city': 'Kathmandu',
            'professional_title': 'Qualified service professional',
            'bio': 'I have relevant professional experience.',
            'years_experience': '5',
            'offered_services': [str(service.pk) for service in services],
        }
        if include_documents:
            for service in services:
                data[f'service_document_{service.pk}'] = SimpleUploadedFile(
                    f'qualification-{service.pk}-{uuid.uuid4().hex}.pdf',
                    b'%PDF-1.4\nprovider qualification',
                    content_type='application/pdf',
                )
        return data

    def test_provider_form_exposes_only_essential_application_fields(self):
        form = ProviderProfileForm(instance=self.profile)

        self.assertTrue({
            'full_name',
            'email',
            'phone_number',
            'professional_title',
            'offered_services',
            'city',
            'profile_photo',
        }.issubset(form.fields))
        self.assertNotIn('years_experience', form.fields)
        self.assertNotIn('working_days', form.fields)
        self.assertNotIn('company_name', form.fields)
        self.assertNotIn('company_address', form.fields)
        self.assertNotIn('identity_document', form.fields)

        response = self.client.get(reverse('edit_provider_profile'))
        self.assertNotContains(response, 'Business name')
        self.assertNotContains(self.client.get(reverse('provider_profile')), 'Business information')
        self.assertContains(response, 'Add a service')
        self.assertContains(response, 'Selected services')
        self.assertContains(response, 'Submit for Verification')
        self.assertNotContains(response, 'bi-wrench')
        self.assertNotContains(response, 'bi-lightning-charge')
        for service in self.services:
            self.assertContains(
                response,
                f'name="service_document_{service.pk}"',
            )

    def test_provider_notifications_are_available_in_the_notification_endpoint(self):
        notification = Notification.objects.create(
            recipient=self.provider,
            title='Application received',
            message='Your application is being reviewed.',
        )

        response = self.client.get(reverse('notification_list'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['unread_count'], 1)
        self.assertEqual(
            response.json()['notifications'][0]['id'],
            notification.pk,
        )

        mark_read_response = self.client.post(
            reverse('mark_as_read', args=[notification.pk]),
        )
        self.assertEqual(mark_read_response.status_code, 302)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

    def test_application_requires_one_document_for_every_selected_service(self):
        response = self.client.post(
            reverse('edit_provider_profile'),
            self.submission_data(self.services[:1], include_documents=False),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'separate supporting document')
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.DRAFT,
        )

    def test_submission_stores_separate_documents_and_enters_pending_review(self):
        response = self.client.post(
            reverse('edit_provider_profile'),
            self.submission_data(self.services),
        )

        self.assertRedirects(response, reverse('provider_profile'))
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.PENDING,
        )
        documents = list(self.profile.service_documents.order_by('service_id'))
        self.assertEqual(len(documents), 2)
        self.assertEqual(
            [document.service_id for document in documents],
            [service.pk for service in self.services],
        )
        self.assertTrue(all(document.status == ProviderServiceDocument.Status.PENDING for document in documents))

        owner_response = self.client.get(
            reverse('provider_document_file', args=('service', documents[0].pk))
        )
        self.assertEqual(owner_response.status_code, 200)
        self.assertEqual(owner_response['Cache-Control'], 'private, no-store')
        with self.assertRaises(ValueError):
            documents[0].document.url

        self.client.force_login(self.other_provider)
        other_provider_response = self.client.get(
            reverse('provider_document_file', args=('service', documents[0].pk))
        )
        self.assertEqual(other_provider_response.status_code, 404)

        administrator = User.objects.create_superuser(
            username='document-admin',
            email='document-admin@example.com',
            password='test-password',
        )
        self.client.force_login(administrator)
        admin_response = self.client.get(
            reverse('provider_document_file', args=('service', documents[0].pk))
        )
        self.assertEqual(admin_response.status_code, 200)

    def test_application_submission_notifies_active_admins(self):
        administrator = User.objects.create_user(
            username='application-notification-admin',
            password='test-password',
            is_staff=True,
        )
        inactive_administrator = User.objects.create_user(
            username='inactive-application-admin',
            password='test-password',
            is_staff=True,
            is_active=False,
        )

        response = self.client.post(
            reverse('edit_provider_profile'),
            self.submission_data(self.services),
        )

        self.assertRedirects(response, reverse('provider_profile'))
        notification = Notification.objects.get(recipient=administrator)
        self.assertEqual(notification.title, 'Provider application submitted')
        self.assertEqual(
            notification.link,
            reverse('admin:servicers_providerprofile_changelist')
            + '?application_status__exact=PENDING',
        )
        self.assertFalse(
            Notification.objects.filter(recipient=inactive_administrator).exists()
        )

    def test_custom_service_is_saved_inactive_with_its_own_document(self):
        category = Category.objects.get(name='Application test category')
        data = {
            'action': 'submit_application',
            'full_name': 'Application Provider',
            'email': 'provider@example.com',
            'phone_number': '9800000000',
            'city': 'Kathmandu',
            'professional_title': 'Home repair specialist',
            'custom_service_names': ['Window installation'],
            'custom_service_categories': [str(category.pk)],
            'custom_service_document_0': SimpleUploadedFile(
                f'window-installation-{uuid.uuid4().hex}.pdf',
                b'%PDF-1.4\nwindow installation qualification',
                content_type='application/pdf',
            ),
        }

        response = self.client.post(reverse('edit_provider_profile'), data)

        self.assertRedirects(response, reverse('provider_profile'))
        service = ServiceListing.objects.get(name='Window installation')
        self.assertFalse(service.is_active)
        self.assertTrue(service.is_provider_submitted)
        document = self.profile.service_documents.get(service=service)
        self.assertEqual(document.status, ProviderServiceDocument.Status.PENDING)
        self.assertTrue(document.document.name)

    def test_admin_service_document_approval_activates_custom_catalogue_service(self):
        category = Category.objects.get(name='Application test category')
        service = ServiceListing.objects.create(
            category=category,
            name='Custom service awaiting review',
            description='Service submitted for review.',
            is_active=False,
            is_provider_submitted=True,
        )
        document = ProviderServiceDocument.objects.create(
            provider=self.profile,
            service=service,
            document=f'provider-verification/test/{uuid.uuid4().hex}.pdf',
            status=ProviderServiceDocument.Status.PENDING,
        )
        administrator = User.objects.create_superuser(
            username='custom-service-admin',
            email='custom-service-admin@example.com',
            password='test-password',
        )
        request = RequestFactory().post('/admin/')
        request.user = administrator
        formset = type('ApprovalFormSet', (), {
            'model': ProviderServiceDocument,
            'queryset': ProviderServiceDocument.objects.filter(pk=document.pk),
            'save': lambda self: ProviderServiceDocument.objects.filter(
                pk=document.pk,
            ).update(status=ProviderServiceDocument.Status.APPROVED),
        })()

        ProviderProfileAdmin(ProviderProfile, AdminSite()).save_formset(
            request,
            form=None,
            formset=formset,
            change=True,
        )

        service.refresh_from_db()
        self.assertTrue(service.is_active)
        self.assertTrue(service.is_provider_submitted)

    def test_pending_application_cannot_be_submitted_again(self):
        self.profile.application_status = ProviderProfile.ApplicationStatus.PENDING
        self.profile.save(update_fields=('application_status',))

        response = self.client.post(
            reverse('edit_provider_profile'),
            self.submission_data(self.services),
        )

        self.assertRedirects(response, reverse('provider_profile'))
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.PENDING,
        )
        self.assertFalse(self.profile.service_documents.exists())

    def test_rejected_application_can_be_corrected_and_resubmitted(self):
        self.profile.application_status = ProviderProfile.ApplicationStatus.REJECTED
        self.profile.application_rejection_reason = 'Please provide service qualifications.'
        self.profile.save(update_fields=(
            'application_status',
            'application_rejection_reason',
        ))
        self.assertContains(
            self.client.get(reverse('provider_profile')),
            'Please provide service qualifications.',
        )

        response = self.client.post(
            reverse('edit_provider_profile'),
            self.submission_data(self.services[:1]),
        )

        self.assertRedirects(response, reverse('provider_profile'))
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.application_status,
            ProviderProfile.ApplicationStatus.PENDING,
        )
        self.assertEqual(self.profile.application_rejection_reason, '')

    def test_detail_approval_includes_pending_documents_once(self):
        from types import SimpleNamespace

        self.profile.offered_services.add(*self.services)
        for service in self.services:
            self.profile.service_documents.create(
                service=service, status='PENDING', document='proof.pdf',
            )
        request = RequestFactory().post('/admin/')
        request.user = User.objects.create_superuser(
            username='detail-admin', email='detail@example.com', password='test-password',
        )
        self.profile.application_status = 'APPROVED'
        form = SimpleNamespace(instance=self.profile, changed_data=['application_status'],
                               save_m2m=lambda: None)
        model_admin = ProviderProfileAdmin(ProviderProfile, AdminSite())
        model_admin.save_model(request, self.profile, form, change=True)
        model_admin.save_related(request, form, [], change=True)
        self.assertEqual(self.profile.service_documents.filter(status='APPROVED').count(), 2)
        self.assertEqual(self.profile.verification_reviews.filter(service_document__isnull=False).count(), 2)
        self.assertNotContains(self.client.get(reverse('provider_profile')), 'Pending review')

    def test_admin_application_decision_is_recorded_and_updates_legacy_flag(self):
        administrator = User.objects.create_superuser(
            username='application-admin',
            email='admin@example.com',
            password='test-password',
        )
        request = RequestFactory().post('/admin/')
        request.user = administrator
        self.profile.application_status = ProviderProfile.ApplicationStatus.APPROVED

        ProviderProfileAdmin(ProviderProfile, AdminSite()).save_model(
            request,
            self.profile,
            form=None,
            change=True,
        )

        self.provider.refresh_from_db()
        self.assertTrue(self.provider.is_approved)
        self.assertTrue(
            ProviderVerificationReview.objects.filter(
                profile=self.profile,
                status=ProviderProfile.ApplicationStatus.APPROVED,
                reviewer=administrator,
            ).exists()
        )

    def test_admin_dashboard_keeps_only_core_tasks_and_navigation(self):
        administrator = User.objects.create_superuser(
            username='admin-panel-test',
            email='admin-panel-test@example.com',
            password='test-password',
        )
        LogEntry.objects.create(
            user=administrator,
            content_type=ContentType.objects.get_for_model(ProviderProfile),
            object_id=str(self.profile.pk),
            object_repr='Provider application',
            action_flag=CHANGE,
            change_message='',
        )
        LogEntry.objects.create(
            user=administrator,
            content_type=ContentType.objects.get_for_model(ServiceRequest),
            object_id='1',
            object_repr='Customer booking',
            action_flag=CHANGE,
            change_message='',
        )
        self.client.force_login(administrator)

        dashboard_response = self.client.get(reverse('admin:index'))
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertNotContains(dashboard_response, 'href="/about/"')
        self.assertNotContains(dashboard_response, 'href="/contact/"')
        self.assertContains(dashboard_response, 'Common tasks')
        self.assertContains(dashboard_response, "Admin's Dashboard")
        self.assertContains(
            dashboard_response,
            'Welcome back, admin! Review marketplace activity and provider applications.',
        )
        self.assertNotContains(dashboard_response, 'Marketplace administration')
        self.assertContains(dashboard_response, 'Admin Profile')
        self.assertContains(dashboard_response, 'admin-notification-toggle')
        self.assertContains(dashboard_response, 'href="/admin/users/user/"')
        self.assertNotContains(dashboard_response, 'role__exact=CUSTOMER')
        self.assertNotContains(dashboard_response, 'role__exact=SERVICER')
        self.assertContains(dashboard_response, 'Provider applications')
        self.assertContains(dashboard_response, 'Bookings')
        self.assertContains(dashboard_response, 'data-activity-filter="all"')
        self.assertContains(dashboard_response, 'data-activity-filter="provider"')
        self.assertContains(dashboard_response, 'data-activity-filter="customer"')
        self.assertContains(dashboard_response, 'data-activity-category="provider"')
        self.assertContains(dashboard_response, 'data-activity-category="customer"')
        self.assertContains(dashboard_response, 'VIEW SITE')
        self.assertNotContains(dashboard_response, 'Platform overview')
        self.assertNotContains(dashboard_response, 'Total customers')
        self.assertNotContains(dashboard_response, 'admin-analytics')
        self.assertNotContains(dashboard_response, 'Provider verification reviews')
        self.assertNotContains(dashboard_response, 'Service request photos')
        dashboard_html = dashboard_response.content.decode()
        self.assertContains(dashboard_response, 'Customer preview')
        self.assertContains(dashboard_response, 'Provider preview')
        self.assertContains(dashboard_response, 'Login preview')
        self.assertLess(dashboard_html.index('>Reviews</a>'), dashboard_html.index('>VIEW SITE</a>'))
        self.assertLess(dashboard_html.index('>VIEW SITE</a>'), dashboard_html.index('>Preview pages</summary>'))
        self.assertLess(dashboard_html.index('>Preview pages</summary>'), dashboard_html.index('>Log out</button>'))
        self.assertEqual(dashboard_html.count('>Log out</button>'), 1)

        app_index_response = self.client.get('/admin/auth/')
        self.assertEqual(app_index_response.status_code, 200)
        self.assertNotContains(
            app_index_response,
            'Authentication and Authorization administration</h1>',
        )
        self.assertEqual(
            app_index_response.content.decode().count(
                'Authentication and Authorization</h1>'
            ),
            1,
        )
        self.assertContains(app_index_response, 'Admin Profile')
        self.assertNotContains(app_index_response, 'Groups Add Change')

        customer_index_response = self.client.get('/admin/customers/')
        self.assertEqual(customer_index_response.status_code, 200)
        self.assertContains(customer_index_response, 'Service requests')
        self.assertContains(customer_index_response, 'Payments')
        self.assertNotContains(customer_index_response, 'Service request photos')
        self.assertNotContains(customer_index_response, 'Add')

        password_response = self.client.get(reverse('admin:password_change'))
        self.assertEqual(password_response.status_code, 200)
        self.assertContains(password_response, 'Password change')
        self.assertContains(password_response, 'Provider applications')
        self.assertNotContains(password_response, 'Authentication and Authorization')

        provider_list_response = self.client.get(
            reverse('admin:servicers_providerprofile_changelist'),
            {'application_status__exact': 'PENDING'},
        )
        self.assertEqual(provider_list_response.status_code, 200)
        self.assertNotContains(
            provider_list_response,
            'Select provider profile to change</h1>',
        )


class CashCollectionConfirmationTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='cod-customer', password='test-password', role='CUSTOMER'
        )
        self.provider = User.objects.create_user(
            username='cod-provider',
            password='test-password',
            role='SERVICER',
            is_approved=True,
        )
        category = Category.objects.create(name='COD test category')
        service = ServiceListing.objects.create(
            category=category,
            name='COD test service',
            description='Test description',
        )
        profile = ProviderProfile.objects.create(
            user=self.provider,
            application_status=ProviderProfile.ApplicationStatus.APPROVED,
        )
        profile.offered_services.add(service)
        ProviderServiceDocument.objects.create(
            provider=profile,
            service=service,
            document='provider-verification/cod-certificate.pdf',
            status=ProviderServiceDocument.Status.APPROVED,
        )
        self.service_request = ServiceRequest.objects.create(
            customer=self.customer,
            servicer=self.provider,
            service=service,
            status='ACCEPTED',
            scheduled_date=timezone.now() + timedelta(days=1),
            address='Test address',
            quote_amount=Decimal('125.00'),
        )
        self.payment = Payment.objects.create(
            service_request=self.service_request,
            method=Payment.Method.CASH,
        )
        self.client.force_login(self.provider)

    def test_customer_cash_bill_reuses_unpaid_record_and_notifies_once(self):
        job = self.service_request
        self.client.post(reverse('complete_job', args=[job.pk]))
        notice = Notification.objects.get(recipient=self.customer, title='Service Completed')
        self.assertIn(f'#booking-{job.pk}', notice.link)
        bill = reverse('booking_bill', args=[job.pk])
        pay = reverse('pay_booking', args=[job.pk])
        self.assertEqual(self.client.get(bill).status_code, 404)
        self.assertEqual(self.client.post(pay, {'payment_method': 'CASH'}).status_code, 404)
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(notice.link), 'Paid by cash')
        summary = self.client.get(bill)
        self.assertContains(summary, 'Bill summary')
        self.assertContains(summary, '125.00')
        self.assertFalse(Notification.objects.filter(link=bill).exists())
        self.assertEqual(self.client.post(pay, {'payment_method': 'CARD'}).status_code, 400)
        for _ in range(2):
            response = self.client.post(pay, {'payment_method': 'CASH', 'amount': '1'})
            self.assertRedirects(response, bill)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'COMPLETED')
        self.assertEqual(self.payment.amount, Decimal('125.00'))
        self.assertIsNotNone(self.payment.completed_at)
        self.assertEqual(job.payments.count(), 1)
        self.assertCountEqual(Notification.objects.filter(link=bill).values_list('recipient_id', flat=True),
                              [self.provider.pk, self.customer.pk])
        self.assertContains(self.client.get(bill), 'Print or save PDF')
        self.client.force_login(self.provider)
        self.assertContains(self.client.get(reverse('provider_payments')), bill)
        self.assertContains(self.client.get(bill), f'Bill KS-{self.payment.pk}')

    def test_bill_access_and_admin_activity(self):
        job = self.service_request
        job.status = 'COMPLETED'
        job.save()
        self.client.force_login(self.customer)
        pay = reverse('pay_booking', args=[job.pk])
        bill = reverse('booking_bill', args=[job.pk])
        self.client.post(pay, {'payment_method': 'CASH'})
        other = User.objects.create_user(username='unrelated', role='CUSTOMER')
        self.client.force_login(other)
        self.assertEqual(self.client.get(bill).status_code, 404)
        self.assertEqual(self.client.post(pay, {'payment_method': 'CASH'}).status_code, 404)
        admin = User.objects.create_superuser(username='bill-admin', email='bill@example.com', password='test-password')
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse('admin:customers_payment_changelist')), bill)
        job.service.name = 'Changed after payment'
        job.service.save()
        self.assertContains(self.client.get(bill), 'COD test service')

    def test_rejected_quote_cannot_be_completed_or_paid(self):
        job = ServiceRequest.objects.create(
            customer=self.customer, servicer=self.provider, service=self.service_request.service,
            status='QUOTED', quote_amount=Decimal('375.00'),
            scheduled_date=timezone.now() + timedelta(days=2), address='Second job',
        )
        self.client.force_login(self.customer)
        reject = reverse('reject_quote', args=[job.pk])
        self.assertRedirects(self.client.post(reject), reverse('customer_dashboard'))
        job.refresh_from_db()
        self.assertEqual(job.status, 'REJECTED')
        self.assertEqual(self.client.post(reject).status_code, 404)
        self.assertEqual(Notification.objects.filter(
            recipient=self.provider, title='Quotation Rejected',
        ).count(), 1)
        self.assertEqual(self.client.post(reverse('accept_quote', args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.post(
            reverse('pay_booking', args=[job.pk]), {'payment_method': 'CASH'},
        ).status_code, 404)
        self.client.force_login(self.provider)
        self.assertEqual(self.client.post(reverse('complete_job', args=[job.pk])).status_code, 404)
        self.assertFalse(job.payments.exists())

    def test_repeat_booking_gets_own_quote_before_payment(self):
        job = ServiceRequest.objects.create(
            customer=self.customer, servicer=self.provider, service=self.service_request.service,
            status='PENDING', scheduled_date=timezone.now() + timedelta(days=2), address='Second job',
        )
        quote_url = reverse('send_quote', args=[job.pk])
        self.assertContains(self.client.get(reverse('servicer_dashboard')), f'#job-{job.pk}')
        self.assertContains(self.client.get(reverse('provider_jobs')), quote_url)
        self.client.post(quote_url, {'quote_amount': '375', 'quote_explanation': 'Parts and labour'})
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse('customer_dashboard')), 'Accept Quotation')
        self.client.post(reverse('accept_quote', args=[job.pk]))
        job.refresh_from_db()
        self.assertEqual(job.status, 'ACCEPTED')
        pay_url = reverse('pay_booking', args=[job.pk])
        for method in ['CASH', 'CARD']:
            self.assertEqual(self.client.post(pay_url, {'payment_method': method}).status_code, 404)
        self.assertFalse(job.payments.exists())
        self.client.force_login(self.provider)
        self.client.post(reverse('complete_job', args=[job.pk]))
        self.assertContains(self.client.get(reverse('provider_jobs')), 'Awaiting customer cash confirmation')
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse('booking_bill', args=[job.pk])), pay_url)
        for _ in range(2):
            self.client.post(pay_url, {'payment_method': 'CASH'})
        self.assertEqual(job.payments.get().amount, Decimal('375.00'))
        self.assertEqual(job.payments.get().status, 'COMPLETED')
