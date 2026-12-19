from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from customers.models import Review, ServiceRequest
from services.models import Category, ServiceListing
from servicers.models import ProviderProfile
from kaamsathi.location import calculate_distance, coordinates
from users.models import User


class LocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create(username='map-user', role='CUSTOMER')
        cls.service = ServiceListing.objects.create(
            category=Category.objects.create(name='Map category'), name='Map service',
        )
        cls.providers = []
        for name, lat in [('far', 27.78), ('unknown', None), ('near', 27.710124)]:
            provider = User.objects.create(
                username=name, role='SERVICER', latitude=lat, longitude=85.3 if lat else None,
            )
            profile = ProviderProfile.objects.create(
                user=provider, application_status='APPROVED',
                working_days=['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
                working_start_time='08:00', working_end_time='18:00',
            )
            profile.offered_services.add(cls.service)
            profile.service_documents.create(service=cls.service, document='fixture.pdf', status='APPROVED')
            cls.providers.append(provider)

    def setUp(self):
        self.client.force_login(self.customer)
        self.url = reverse('provider_list', args=[self.service.pk])
        self.args = [self.service.pk, self.providers[-1].pk]

    def locate(self, **data):
        return self.client.post(reverse('save_customer_location'), data, content_type='application/json')

    def test_distance_and_validation(self):
        self.assertEqual(calculate_distance(0, 0, 0, 1), 111.19)
        self.assertEqual(calculate_distance(0, 0, 0, 0), 0)
        for lat, lon in [(91, 0), (0, -181), ('NaN', 0), (0, 'Infinity'), ('', 1)]:
            with self.subTest(latitude=lat, longitude=lon):
                with self.assertRaises(ValueError):
                    coordinates(lat, lon)
                self.assertEqual(self.locate(latitude=lat, longitude=lon).status_code, 400)

    def test_rating_sort_includes_other_services_and_keeps_unrated_providers(self):
        far, unrated, near = self.providers
        other = ServiceListing.objects.create(category=self.service.category, name='Other service')
        for provider, service, rating in [(near, self.service, 3), (near, other, 5), (far, self.service, 5)]:
            job = ServiceRequest.objects.create(
                customer=self.customer, servicer=provider, service=service,
                scheduled_date=timezone.now(), status='COMPLETED', address='Test address',
            )
            Review.objects.create(service_request=job, rating=rating)

        response = self.client.get(self.url, {'sort': 'rating'})
        self.assertEqual(
            [(p.user_id, p.average_rating, p.review_count) for p in response.context['providers']],
            [(far.pk, 5, 1), (near.pk, 4, 2), (unrated.pk, None, 0)],
        )
        detail = self.client.get(reverse('provider_detail', args=self.args))
        profile = detail.context['profile']
        self.assertEqual((profile.average_rating, profile.review_count), (4, 2))

    def test_session_sort_filter_and_approximation(self):
        self.assertContains(self.client.get(self.url), 'Use My Current Location')
        self.locate(latitude=27.7, longitude=85.3)
        response = self.client.get(self.url)
        self.assertContains(response, '1.11 km away')
        self.assertNotContains(response, '27.710124')
        self.assertEqual([p.user.username for p in response.context['providers']], ['near', 'far', 'unknown'])
        self.assertEqual(len(self.client.get(self.url, {'radius': 3}).context['markers']), 1)
        self.assertContains(self.client.get(reverse('provider_detail', args=self.args)), '1.11 km away')
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.latitude)
        session = self.client.session
        session['browse_point']['expires'] = 0
        session.save()
        self.assertNotContains(self.client.get(self.url), 'km away')

    def test_save_clear_and_roles(self):
        self.locate(latitude=0, longitude=0, remember=True, source='gps', accuracy=12)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.location_accuracy_m, 12)
        self.assertIsNotNone(self.customer.location_updated_at)
        self.locate(clear=True)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.latitude)
        self.client.force_login(self.providers[0])
        self.assertEqual(self.locate(latitude=0, longitude=0).status_code, 403)
        self.client.post(reverse('save_provider_location'), {'latitude': 0, 'longitude': 0, 'radius': 6})
        self.assertEqual(ProviderProfile.objects.get(user=self.providers[0]).service_radius_km, 6)
        self.assertContains(self.client.get(reverse('provider_location')), 'data-picker="provider"')

    def book(self, **data):
        start = (timezone.localtime() + timedelta(days=2)).replace(hour=10, minute=0)
        return self.client.post(reverse('book_service', args=self.args), dict(
            scheduled_date=start.strftime('%Y-%m-%dT%H:%M'), address='Private street', **data,
        ))

    def test_unshared_and_invalid_pin(self):
        self.assertContains(self.client.get(reverse('provider_booking_form', args=self.args)), 'share_booking_location')
        self.book(latitude=95, longitude=0, share_booking_location='on')
        self.assertFalse(ServiceRequest.objects.exists())
        self.book(latitude=27, longitude=85)
        self.assertIsNone(ServiceRequest.objects.get().latitude)

    def test_only_assigned_provider_during_accepted_booking(self):
        self.book(latitude='27.714347', longitude=85, share_booking_location='on')
        self.assertContains(self.client.get(reverse('customer_dashboard')), '27.714347')
        job = ServiceRequest.objects.get()
        self.client.force_login(self.providers[-1])
        for state in ['PENDING', 'QUOTED', 'ACCEPTED', 'CANCELLED', 'REJECTED', 'COMPLETED']:
            job.status = state
            job.save()
            response = self.client.get(reverse('provider_jobs'))
            check = self.assertContains if state == 'ACCEPTED' else self.assertNotContains
            check(response, '27.714347')
            check(response, 'Private street')
        job.status = 'ACCEPTED'
        job.save()
        self.client.force_login(self.providers[0])
        self.assertNotContains(self.client.get(reverse('provider_jobs')), '27.714347')
