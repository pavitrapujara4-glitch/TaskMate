from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from customers.models import Payment, ServiceRequest
from services.models import Category, ServiceListing
from servicers.models import ProviderProfile, ProviderServiceDocument
from users.models import User


class ProviderVisibilityTests(TestCase):
    def setUp(self):
        customer = User.objects.create_user(
            username='visibility-customer',
            password='test-password',
            role='CUSTOMER',
        )
        self.customer = customer
        self.provider = User.objects.create_user(
            username='visibility-provider',
            password='test-password',
            role='SERVICER',
            is_approved=False,
        )
        category = Category.objects.create(name='Visibility test category')
        self.service = ServiceListing.objects.create(
            category=category,
            name='Visibility test service',
            description='Test description',
        )
        self.profile = ProviderProfile.objects.create(user=self.provider)
        self.profile.offered_services.add(self.service)
        self.client.force_login(customer)

    def test_provider_without_application_approval_is_hidden(self):
        response = self.client.get(
            reverse('provider_list', args=[self.service.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.profile, response.context['providers'])

    def test_customer_dashboard_has_personal_greeting_without_open_requests(self):
        response = self.client.get(reverse('customer_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Visibility-Customer')
        self.assertContains(response, 'Welcome back, Visibility-Customer!')
        self.assertContains(response, 'Trusted help for your home')
        self.assertNotContains(response, 'Hello,')
        self.assertNotContains(response, 'Post Open Request')
        self.assertNotContains(
            response,
            'class="navbar-nav ks-primary-links mb-2 mb-lg-0"',
        )
        self.assertNotContains(response, 'id="accountDropdown"')
        self.assertContains(response, 'data-dashboard-tab="dashboard"')
        self.assertContains(response, 'data-dashboard-tab="bookings"')
        self.assertContains(response, 'data-dashboard-tab="services"')
        self.assertContains(response, 'data-dashboard-view="bookings" hidden')
        self.assertContains(response, 'data-dashboard-view="services" hidden')
        self.assertNotContains(response, 'class="tm-profile-btn"')
        self.assertEqual(
            self.client.get(
                f'/customers/service/{self.service.pk}/open-request/'
            ).status_code,
            404,
        )

        public_home = self.client.get(reverse('home'))
        self.assertNotContains(public_home, 'ks-primary-links')

    def test_customer_can_update_profile_details(self):
        response = self.client.post(
            reverse('customer_profile'),
            {
                'action': 'update_profile',
                'first_name': 'Maya',
                'last_name': 'Sharma',
                'email': 'maya@example.com',
                'phone_number': '9800000000',
                'location_address': 'Kathmandu',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, 'Maya')
        self.assertEqual(self.customer.last_name, 'Sharma')
        self.assertEqual(self.customer.email, 'maya@example.com')
        self.assertEqual(self.customer.phone_number, '9800000000')
        self.assertEqual(self.customer.location_address, 'Kathmandu')
        self.assertContains(response, 'Your profile information has been updated.')

    def test_customer_profile_rejects_invalid_email_and_phone(self):
        response = self.client.post(
            reverse('customer_profile'),
            {
                'action': 'update_profile',
                'first_name': 'Maya',
                'last_name': 'Sharma',
                'email': 'not-an-email',
                'phone_number': '123',
                'location_address': 'Kathmandu',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Enter a valid email address.')
        self.assertContains(response, 'Enter exactly 10 digits.')
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, '')
        self.assertIsNone(self.customer.phone_number)

    def test_provider_is_visible_only_after_application_and_service_approval(self):
        self.profile.application_status = ProviderProfile.ApplicationStatus.APPROVED
        self.profile.save(update_fields=('application_status',))
        self.provider.is_approved = True
        self.provider.save(update_fields=('is_approved',))
        ProviderServiceDocument.objects.create(
            provider=self.profile,
            service=self.service,
            document='provider-verification/test-certificate.pdf',
            status=ProviderServiceDocument.Status.PENDING,
        )

        pending_service_response = self.client.get(
            reverse('provider_list', args=[self.service.pk])
        )
        self.assertNotIn(self.profile, pending_service_response.context['providers'])

        self.profile.service_documents.update(status=ProviderServiceDocument.Status.APPROVED)
        approved_service_response = self.client.get(
            reverse('provider_list', args=[self.service.pk])
        )
        self.assertIn(self.profile, approved_service_response.context['providers'])
        self.assertContains(approved_service_response, 'Visibility test category')
        self.assertContains(approved_service_response, 'Visibility test service')

        self.profile.company_name = 'Legacy business'
        self.profile.company_email = 'legacy@example.com'
        self.profile.save(update_fields=['company_name', 'company_email'])
        self.provider.email = 'personal@example.com'
        self.provider.save(update_fields=['email'])
        provider_detail_response = self.client.get(
            reverse(
                'provider_detail',
                args=[self.service.pk, self.provider.pk],
            )
        )
        self.assertEqual(provider_detail_response.status_code, 200)
        self.assertContains(provider_detail_response, 'Visibility test category')
        self.assertContains(provider_detail_response, 'personal@example.com')
        self.assertNotContains(provider_detail_response, 'legacy@example.com')
        self.assertNotContains(provider_detail_response, 'Legacy business')


class PaymentAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='payment-admin',
            email='payment-admin@example.com',
            password='test-password',
        )
        self.customer = User.objects.create_user(
            username='payment-customer',
            password='test-password',
            role='CUSTOMER',
        )
        category = Category.objects.create(name='Payment admin category')
        service = ServiceListing.objects.create(
            category=category,
            name='Payment admin service',
            description='Payment admin test service.',
        )
        request = ServiceRequest.objects.create(
            customer=self.customer,
            service=service,
            status='QUOTED',
            scheduled_date=timezone.now() + timedelta(days=1),
            address='Test address',
            quote_amount=Decimal('250.00'),
        )
        self.payment = Payment.objects.create(
            service_request=request,
            method=Payment.Method.CASH,
            status=Payment.Status.PENDING,
        )
        self.client.force_login(self.admin)

    def test_payment_admin_is_searchable_and_read_only(self):
        changelist = self.client.get(
            reverse('admin:customers_payment_changelist'),
            {'q': self.customer.username},
        )

        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, self.customer.username)
        self.assertContains(changelist, 'Cash')

        change_page = self.client.get(
            reverse('admin:customers_payment_change', args=[self.payment.pk])
        )
        self.assertEqual(change_page.status_code, 200)
        self.assertContains(change_page, 'Transaction details')
        self.assertEqual(
            self.client.get(reverse('admin:customers_payment_add')).status_code,
            403,
        )
