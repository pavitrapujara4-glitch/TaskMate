import json
import tempfile
from io import StringIO
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from customers.models import Payment, ServiceRequest
from services.models import Category, ServiceListing
from .forms import CustomUserCreationForm
from servicers.forms import ProviderProfileForm
from servicers.models import ProviderProfile


class PublicRegistrationRoleTests(TestCase):
    def test_admin_role_is_not_offered(self):
        form = CustomUserCreationForm()

        self.assertEqual(
            [value for value, _label in form.fields['role'].choices],
            ['CUSTOMER', 'SERVICER'],
        )

    def test_admin_role_is_rejected(self):
        form = CustomUserCreationForm(data={
            'username': 'newuser',
            'email': 'newuser@example.com',
            'role': 'ADMIN',
            'phone_number': '9800000000',
            'password1': 'Zq7!mn',
            'password2': 'Zq7!mn',
        })

        self.assertFalse(form.is_valid())
        self.assertIn('role', form.errors)

    def test_service_selection_is_available_in_profile_not_registration(self):
        registration_form = CustomUserCreationForm()

        self.assertNotIn('offered_services', registration_form.fields)
        self.assertIn('offered_services', ProviderProfileForm.base_fields)

    def test_phone_number_requires_exactly_10_digits(self):
        phone_field = CustomUserCreationForm.base_fields['phone_number']

        self.assertEqual(phone_field.clean('9800000000'), '9800000000')
        for phone_number in ('', '980000000', '98000000000', '98-00000000'):
            with self.subTest(phone_number=phone_number):
                with self.assertRaises(ValidationError):
                    phone_field.clean(phone_number)

    def test_password_requires_five_to_eight_chars_number_and_special(self):
        user = get_user_model()(username='testuser')
        validate_password('Zq7!m', user)
        validate_password('Zq7!mnop', user)

        for password in ('Zq7!', 'Zq7!mnopq', 'Zq!mn', 'Zq7mn'):
            with self.subTest(password=password):
                with self.assertRaises(ValidationError):
                    validate_password(password, user)


class ProviderAccountAccessTests(TestCase):
    def test_provider_can_log_in_and_open_dashboard_without_approval(self):
        User = get_user_model()
        User.objects.create_user(
            username='new-provider',
            password='test-password',
            role='SERVICER',
            is_approved=False,
        )

        response = self.client.post(reverse('login'), {
            'username': 'new-provider',
            'password': 'test-password',
        })

        self.assertRedirects(
            response,
            reverse('servicer_dashboard'),
            fetch_redirect_response=False,
        )
        dashboard_response = self.client.get(reverse('servicer_dashboard'))
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertContains(dashboard_response, 'Dashboard')
        self.assertNotContains(dashboard_response, 'accountDropdown')
        self.assertNotContains(dashboard_response, 'href="/about/"')
        self.assertNotContains(dashboard_response, 'href="/contact/"')
        self.assertNotContains(dashboard_response, 'href="/users/login/"')


class SeedDemoUsersCommandTests(TestCase):
    def setUp(self):
        self.media_temp = tempfile.TemporaryDirectory()
        self.backup_temp = tempfile.TemporaryDirectory()
        self.seed_password = 'Fix!271A'
        settings_override = override_settings(
            DEMO_SEED_PASSWORD=self.seed_password,
            MEDIA_ROOT=Path(self.media_temp.name) / 'media',
            PRIVATE_MEDIA_ROOT=Path(self.media_temp.name) / 'private-media',
            DEMO_SEED_BACKUP_DIR=Path(self.backup_temp.name) / 'backups',
        )
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.addCleanup(self.media_temp.cleanup)
        self.addCleanup(self.backup_temp.cleanup)

        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='seed-admin',
            email='seed-admin@example.com',
            password='test-password',
            role='ADMIN',
        )
        self.cleaning = Category.objects.create(name='Cleaning')
        self.repair = Category.objects.create(name='Repair')
        self.empty_category = Category.objects.create(name='Home Cleaning')
        for category, service_names in (
            (self.cleaning, ('Deep House Cleaning', 'Sofa Steam Wash')),
            (self.repair, ('Emergency Plumbing',)),
        ):
            for name in service_names:
                ServiceListing.objects.create(
                    category=category,
                    name=name,
                    description=f'{name} demo service',
                    is_active=True,
                )

    def test_seed_creates_repeatable_accounts_images_and_balanced_categories(self):
        old_demo_provider = self.User.objects.create_user(
            username='provider10',
            password='old-password',
            role='SERVICER',
        )
        ProviderProfile.objects.create(user=old_demo_provider)
        unrelated_customer = self.User.objects.create_user(
            username='keep-customer',
            password='test-password',
            role='CUSTOMER',
        )
        unrelated_provider = self.User.objects.create_user(
            username='keep-provider',
            password='test-password',
            role='SERVICER',
        )
        output = StringIO()

        call_command('seed_demo_users', stdout=output)

        self.assertTrue(self.User.objects.filter(pk=self.admin.pk).exists())
        self.assertTrue(self.User.objects.filter(pk=unrelated_customer.pk).exists())
        self.assertTrue(self.User.objects.filter(pk=unrelated_provider.pk).exists())
        self.assertEqual(
            self.User.objects.filter(role='CUSTOMER', is_staff=False).count(),
            6,
        )
        self.assertEqual(
            self.User.objects.filter(role='SERVICER', is_staff=False).count(),
            11,
        )
        self.assertEqual(Category.objects.count(), 3)
        self.assertEqual(ServiceListing.objects.count(), 3)
        self.assertFalse(self.User.objects.filter(pk=old_demo_provider.pk).exists())

        demo_customers = list(self.User.objects.filter(
            username__startswith='customer',
            role='CUSTOMER',
        ).order_by('username'))
        demo_providers = list(self.User.objects.filter(
            username__startswith='provider',
            role='SERVICER',
        ).select_related('provider_profile').order_by('username'))
        self.assertEqual(len(demo_customers), 5)
        self.assertEqual(len(demo_providers), 10)
        self.assertTrue(all(user.check_password(self.seed_password) for user in demo_customers))
        self.assertTrue(all(user.check_password(self.seed_password) for user in demo_providers))
        self.assertTrue(all(
            authenticate(username=user.username, password=self.seed_password)
            for user in demo_customers + demo_providers
        ))

        for user in demo_customers:
            self.assertTrue(user.profile_picture.name.startswith('profile_pictures/pic'))
            self.assertIn(
                user.profile_picture.name.split('/')[-1],
                {f'pic{number}.jpg' for number in range(1, 6)},
            )
        for user in demo_providers:
            profile = user.provider_profile
            self.assertEqual(
                profile.application_status,
                ProviderProfile.ApplicationStatus.DRAFT,
            )
            self.assertEqual(profile.offered_services.count(), 1)
            self.assertIsNotNone(user.latitude)
            self.assertIsNotNone(user.longitude)
            self.assertEqual(user.location_address, profile.service_area)
            self.assertIn(profile.city, profile.service_area)
            self.assertTrue(profile.service_radius_km)
            self.assertFalse(profile.company_name)
            for field in (profile.service_area, profile.professional_title, profile.bio, profile.skills):
                self.assertNotRegex(field.lower(), r'demo|sample|local testing')
            self.assertFalse(profile.service_documents.exists())

        distribution = {
            category.name: ProviderProfile.objects.filter(
                user__username__in=[user.username for user in demo_providers],
                offered_services__category=category,
            ).distinct().count()
            for category in (self.cleaning, self.repair)
        }
        self.assertEqual(distribution, {'Cleaning': 5, 'Repair': 5})
        self.assertEqual(
            ProviderProfile.objects.filter(
                user__username__in=[user.username for user in demo_providers],
                offered_services__category=self.empty_category,
            ).count(),
            0,
        )

        image_paths = list((Path(self.media_temp.name) / 'media').rglob('*.jpg'))
        self.assertEqual(len(image_paths), 15)
        self.assertIn(
            'Cleaning: provider1, provider2, provider3, provider4, provider5 (5)',
            output.getvalue(),
        )
        self.assertIn(
            'Repair: provider6, provider7, provider8, provider9, provider10 (5)',
            output.getvalue(),
        )

        backups = list((Path(self.backup_temp.name) / 'backups').glob('*.json'))
        self.assertEqual(len(backups), 1)
        backup_data = json.loads(backups[0].read_text())
        self.assertTrue(any(
            item['model'] == 'users.user'
            and item['fields']['username'] == 'provider10'
            for item in backup_data
        ))

        call_command('seed_demo_users', stdout=StringIO())
        self.assertEqual(
            self.User.objects.filter(role='CUSTOMER', is_staff=False).count(),
            6,
        )
        self.assertEqual(
            self.User.objects.filter(role='SERVICER', is_staff=False).count(),
            11,
        )
        self.assertEqual(
            len(list((Path(self.media_temp.name) / 'media').rglob('*.jpg'))),
            15,
        )
        self.assertEqual(
            len(list((Path(self.backup_temp.name) / 'backups').glob('*.json'))),
            2,
        )

    def test_explicit_cleanup_preserves_admin_and_catalogue(self):
        legacy_customer = self.User.objects.create_user(
            username='legacy-customer',
            password='test-password',
            role='CUSTOMER',
        )
        legacy_provider = self.User.objects.create_user(
            username='legacy-provider',
            password='test-password',
            role='SERVICER',
        )

        call_command(
            'seed_demo_users',
            clean_existing_customer_provider_accounts=True,
            stdout=StringIO(),
        )

        self.assertFalse(self.User.objects.filter(pk=legacy_customer.pk).exists())
        self.assertFalse(self.User.objects.filter(pk=legacy_provider.pk).exists())
        self.assertTrue(self.User.objects.filter(pk=self.admin.pk).exists())
        self.assertEqual(
            self.User.objects.filter(role='CUSTOMER', is_staff=False).count(),
            5,
        )
        self.assertEqual(
            self.User.objects.filter(role='SERVICER', is_staff=False).count(),
            10,
        )
        self.assertEqual(Category.objects.count(), 3)
        self.assertEqual(ServiceListing.objects.count(), 3)

    def test_cleanup_refuses_customer_accounts_with_protected_payments(self):
        customer = self.User.objects.create_user(
            username='customer1',
            password='old-password',
            role='CUSTOMER',
        )
        service = ServiceListing.objects.filter(is_active=True).first()
        service_request = ServiceRequest.objects.create(
            customer=customer,
            service=service,
            scheduled_date=timezone.now() + timedelta(days=1),
            address='Demo booking address',
            quote_amount=Decimal('100.00'),
        )
        Payment.objects.create(
            service_request=service_request,
            method=Payment.Method.CASH,
        )

        with self.assertRaises(CommandError):
            call_command('seed_demo_users', stdout=StringIO())

        self.assertTrue(self.User.objects.filter(pk=customer.pk).exists())
        self.assertFalse(self.User.objects.filter(username='provider1').exists())
        self.assertFalse(
            (Path(self.backup_temp.name) / 'backups').exists()
        )


class AdminSitePreviewTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username='preview-admin',
            email='preview-admin@example.com',
            password='test-password',
        )
        self.client.force_login(self.admin)

    def test_customer_and_provider_admin_lists_are_role_filtered(self):
        User = get_user_model()
        customer = User.objects.create_user(
            username='list-customer',
            role='CUSTOMER',
        )
        provider = User.objects.create_user(
            username='list-provider',
            role='SERVICER',
        )
        User.objects.create_user(
            username='list-admin-role',
            role='ADMIN',
        )
        provider_profile = ProviderProfile.objects.create(
            user=provider,
            application_status=ProviderProfile.ApplicationStatus.PENDING,
        )
        ProviderProfile.objects.create(user=self.admin)

        customer_response = self.client.get(
            reverse('admin:users_user_changelist'),
            {'role__exact': 'CUSTOMER'},
        )
        self.assertEqual(customer_response.status_code, 200)
        customer_rows = list(customer_response.context['cl'].result_list)
        self.assertEqual([user.pk for user in customer_rows], [customer.pk])

        provider_response = self.client.get(
            reverse('admin:users_user_changelist'),
            {'role__exact': 'SERVICER'},
        )
        self.assertEqual(provider_response.status_code, 200)
        provider_rows = list(provider_response.context['cl'].result_list)
        self.assertEqual([user.pk for user in provider_rows], [provider.pk])

        application_response = self.client.get(
            reverse('admin:servicers_providerprofile_changelist'),
            {'application_status__exact': 'PENDING'},
        )
        self.assertEqual(application_response.status_code, 200)
        profile_rows = list(application_response.context['cl'].result_list)
        self.assertEqual([profile.pk for profile in profile_rows], [provider_profile.pk])

        all_accounts_response = self.client.get(
            reverse('admin:users_user_changelist')
        )
        all_account_ids = {
            user.pk for user in all_accounts_response.context['cl'].result_list
        }
        self.assertEqual(
            all_account_ids,
            {customer.pk, provider.pk},
        )

    def test_user_delete_confirmation_has_readable_light_theme(self):
        user = get_user_model().objects.create_user(
            username='delete-preview',
            role='CUSTOMER',
        )

        response = self.client.get(
            reverse('admin:users_user_delete', args=(user.pk,))
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'body.delete-confirmation')
        self.assertContains(response, 'color-scheme: light')
        self.assertContains(
            response,
            'body.delete-confirmation #content form .cancel-link',
        )

    def test_staff_can_open_read_only_portal_and_login_previews(self):
        customer_response = self.client.get(reverse('admin_customer_preview'))
        self.assertEqual(customer_response.status_code, 200)
        self.assertContains(customer_response, 'Customer portal preview')
        self.assertContains(customer_response, 'Return to Admin Panel')
        self.assertContains(customer_response, 'Plumbing')
        self.assertEqual(customer_response.content.count(b'Return to Admin Panel'), 1)
        self.assertNotContains(customer_response, 'id="notificationDropdown"')
        self.assertNotContains(customer_response, '>Logout</button>')
        self.assertNotContains(customer_response, 'Open admin panel')
        self.assertContains(
            customer_response,
            f'href="{reverse("admin_customer_profile_preview")}"',
        )
        self.assertNotContains(customer_response, 'href="/customers/profile/"')
        self.assertNotContains(
            customer_response,
            'href="/customers/service/0/providers/"',
        )

        provider_response = self.client.get(reverse('admin_provider_preview'))
        self.assertEqual(provider_response.status_code, 200)
        self.assertContains(provider_response, 'Provider portal preview')
        self.assertContains(provider_response, 'Return to Admin Panel')
        self.assertContains(provider_response, 'Demo Provider')
        self.assertEqual(provider_response.content.count(b'Return to Admin Panel'), 1)
        self.assertNotContains(provider_response, 'id="notificationDropdown"')
        self.assertNotContains(provider_response, 'id="notification-menu"')
        self.assertNotContains(provider_response, 'action="/users/logout/"')
        self.assertNotContains(provider_response, 'Open admin panel')
        provider_html = provider_response.content.decode()
        provider_main_start = provider_html.index('<main class="provider-main">')
        provider_content_start = provider_html.index('<h2>Demo Provider', provider_main_start)
        provider_main_end = provider_html.index('</main>', provider_main_start)
        self.assertLess(provider_content_start, provider_main_end)

        login_response = self.client.get(reverse('admin_login_preview'))
        self.assertEqual(login_response.status_code, 200)
        self.assertContains(login_response, 'Read-only Admin preview')
        self.assertContains(login_response, 'Return to Admin Panel')
        self.assertEqual(login_response.content.count(b'Return to Admin Panel'), 1)
        self.assertNotContains(login_response, 'id="notificationDropdown"')
        self.assertNotContains(login_response, '>Logout</button>')
        self.assertRegex(login_response.content.decode(), r'<fieldset\s+disabled(?:="")?>')
        self.assertNotContains(login_response, 'csrfmiddlewaretoken')

        profile_response = self.client.get(
            reverse('admin_customer_profile_preview')
        )
        self.assertEqual(profile_response.status_code, 200)
        self.assertContains(profile_response, 'Customer profile preview')
        self.assertContains(profile_response, 'demo-customer')
        self.assertContains(profile_response, 'Alex Morgan')
        self.assertContains(profile_response, 'alex@example.test')
        self.assertContains(
            profile_response,
            f'href="{reverse("admin_customer_preview")}"',
        )
        self.assertEqual(profile_response.content.count(b'Return to Admin Panel'), 1)
        self.assertNotContains(profile_response, 'Edit Profile')
        self.assertNotContains(profile_response, 'Choose Profile Picture')
        self.assertNotContains(profile_response, 'id="profileEditForm"')
        self.assertNotContains(profile_response, 'csrfmiddlewaretoken')

    def test_provider_preview_navigation_opens_read_only_demo_sections(self):
        sections = (
            ('profile', 'My Provider Profile', 'Taylor Green'),
            ('jobs', 'Manage Bookings', "You don't have any bookings yet."),
            ('reviews', 'Customer Reviews', 'Demo Customer'),
            ('location', 'My Service Location', 'Thamel, Kathmandu'),
        )

        for section, title, sample_content in sections:
            with self.subTest(section=section):
                response = self.client.get(
                    reverse('admin_provider_preview_section', args=[section])
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, title)
                self.assertContains(response, sample_content)
                self.assertContains(response, 'Return to Admin Panel')
                self.assertEqual(response.content.count(b'Return to Admin Panel'), 1)
                self.assertContains(
                    response,
                    reverse('admin_provider_preview_section', args=['profile']),
                )
                self.assertNotContains(response, 'id="notificationDropdown"')
                self.assertNotContains(response, 'action="/users/logout/"')
                self.assertNotContains(response, 'csrfmiddlewaretoken')

        location_response = self.client.get(
            reverse('admin_provider_preview_section', args=['location'])
        )
        self.assertContains(location_response, 'id="locationAddress"')
        self.assertContains(location_response, 'disabled')

        for preview_name in (
            'admin_customer_preview',
            'admin_customer_profile_preview',
            'admin_provider_preview',
            'admin_login_preview',
        ):
            with self.subTest(preview=preview_name):
                response = self.client.post(reverse(preview_name))
                self.assertEqual(response.status_code, 405)

    def test_non_staff_users_cannot_open_previews(self):
        customer = get_user_model().objects.create_user(
            username='preview-customer',
            password='test-password',
            role='CUSTOMER',
        )
        self.client.force_login(customer)

        for preview_name in (
            'admin_customer_preview',
            'admin_customer_profile_preview',
            'admin_provider_preview',
            'admin_login_preview',
        ):
            with self.subTest(preview=preview_name):
                response = self.client.get(reverse(preview_name))
                self.assertEqual(response.status_code, 302)
                self.assertIn('/admin/login/', response['Location'])

    def test_staff_home_preview_has_one_return_action_without_admin_ctas(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.count(b'Return to Admin Panel'), 1)
        self.assertNotContains(response, 'Open admin panel')
        self.assertNotContains(response, 'id="notificationDropdown"')
        self.assertNotContains(response, '>Logout</button>')

    def test_public_header_omits_home_about_and_contact_navigation(self):
        self.client.logout()

        for url_name in ('home', 'login'):
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'ks-primary-links')
