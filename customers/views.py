import json
from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from notifications.models import Notification
from services.models import ServiceListing
from servicers.models import ProviderProfile, ProviderServiceDocument
from kaamsathi.location import (
    browsing_location, calculate_distance, coordinates, location_data,
    point, provider_marker, save_location,
)

from .forms import CustomerProfileForm
from .models import Payment, Review, ServiceRequest, ServiceRequestPhoto


def get_valid_appointment_date(value):
    if not value:
        return None

    try:
        appointment_date = datetime.fromisoformat(value)

        if timezone.is_naive(appointment_date):
            appointment_date = timezone.make_aware(
                appointment_date,
                timezone.get_current_timezone()
            )

        if appointment_date <= timezone.now():
            return None

        return appointment_date

    except (ValueError, TypeError):
        return None


def verified_provider_profiles_for_service(service):
    # The approved document must belong to the requested service, not just the provider.
    return ProviderProfile.objects.filter(
        application_status=ProviderProfile.ApplicationStatus.APPROVED,
        offered_services=service,
        service_documents__service=service,
        service_documents__status=ProviderServiceDocument.Status.APPROVED,
        user__role='SERVICER',
        user__is_blocked=False,
        user__is_active=True,
    ).distinct()


def _providers_with_ratings(service):
    # Eligibility is service-specific, but reviews cover all of a provider's jobs.
    return verified_provider_profiles_for_service(service).select_related('user').annotate(
        average_rating=Avg('user__jobs_assigned__review__rating'),
        review_count=Count('user__jobs_assigned__review'),
    )


def _booking_target(service_id, provider_id):
    # Recheck eligibility on POST in case approval changed while the form was open.
    service = get_object_or_404(ServiceListing, pk=service_id, is_active=True)
    profile = get_object_or_404(
        verified_provider_profiles_for_service(service).select_related('user'),
        user_id=provider_id,
    )
    return service, profile


@login_required
def dashboard_view(request):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    services = ServiceListing.objects.filter(is_active=True)

    history = ServiceRequest.objects.filter(
        customer=request.user
    ).select_related('servicer', 'service').prefetch_related('payments').order_by('-request_date')

    for booking in history:
        booking.service_pin = point(booking) if booking.share_booking_location else None
        booking.distance_from_provider = None

        if (
            booking.servicer
            and booking.latitude is not None
            and booking.longitude is not None
            and booking.servicer.latitude is not None
            and booking.servicer.longitude is not None
        ):
            booking.distance_from_provider = calculate_distance(
                booking.latitude,
                booking.longitude,
                booking.servicer.latitude,
                booking.servicer.longitude
            )

    total_bookings = history.count()

    active_bookings = history.filter(
        status__in=['PENDING', 'QUOTED', 'ACCEPTED']
    ).count()

    completed_bookings = history.filter(
        status='COMPLETED'
    ).count()

    cancelled_bookings = history.filter(
        status='CANCELLED'
    ).count()
    status_counts = {
        row['status']: row['count']
        for row in history.values('status').annotate(count=Count('id'))
    }
    booking_statuses = [
        {
            'label': label,
            'count': status_counts.get(value, 0),
            'percentage': round(status_counts.get(value, 0) * 100 / total_bookings)
            if total_bookings else 0,
        }
        for value, label in ServiceRequest.STATUS_CHOICES
        if status_counts.get(value, 0)
    ]

    return render(request, 'customers/dashboard.html', {
        'services': services,
        'history': history,
        'total_bookings': total_bookings,
        'active_bookings': active_bookings,
        'completed_bookings': completed_bookings,
        'cancelled_bookings': cancelled_bookings,
        'booking_statuses': booking_statuses,
        'greeting_name': request.user.first_name or request.user.username,
    })

@login_required
@require_POST
@transaction.atomic
def cancel_booking(request, request_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    booking = get_object_or_404(
        ServiceRequest.objects.select_for_update(),
        id=request_id,
        customer=request.user,
        status__in=['PENDING', 'QUOTED', 'ACCEPTED']
    )

    booking.status = 'CANCELLED'
    booking.save(update_fields=['status'])

    if booking.servicer:
        Notification.objects.create(
            recipient=booking.servicer,
            title='Booking Cancelled',
            message=(
                f'{request.user.username} cancelled the '
                f'{booking.service.name} booking.'
            ),
            link='/servicers/dashboard/'
        )

    return redirect('customer_dashboard')
@login_required
def customer_profile(request):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    if request.method == 'POST':
        if request.POST.get('action') == 'update_profile':
            form = CustomerProfileForm(request.POST, instance=request.user)
            if form.is_valid():
                form.save()
                messages.success(request, 'Your profile information has been updated.')
                return redirect('customer_profile')
        else:
            profile_picture = request.FILES.get('profile_picture')

            if profile_picture:
                request.user.profile_picture = profile_picture
                request.user.save(update_fields=['profile_picture'])
                messages.success(request, 'Your profile picture has been updated.')

            return redirect('customer_profile')
    else:
        form = CustomerProfileForm(instance=request.user)

    return render(
        request,
        'customers/customer_profile.html',
        {
            'form': form,
            'customer_display_user': request.user,
            'location': browsing_location(request),
        },
    )
@login_required
@require_POST
def save_customer_location(request):
    if request.user.role != 'CUSTOMER':
        return JsonResponse(
            {'error': 'Unauthorized'},
            status=403
        )

    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError('Expected a location.')
        if data.get('clear'):
            request.session.pop('browse_point', None)
            save_location(request.user, dict(latitude=None, longitude=None,
                          location_updated_at=None, location_accuracy_m=None, location_source=''))
        else:
            values = location_data(data)
            if data.get('remember') is True:
                save_location(request.user, values)
                request.session.pop('browse_point', None)
            else:
                now = values['location_updated_at']
                request.session['browse_point'] = dict(
                    point=[float(values['latitude']), float(values['longitude'])],
                    source=values['location_source'], accuracy=values['location_accuracy_m'],
                    updated=timezone.localtime(now).strftime('%b %d, %H:%M'),
                    expires=now.timestamp() + 3600, saved=False,
                )
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({'success': True})


@login_required
def provider_list(request, service_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    service = get_object_or_404(ServiceListing, pk=service_id, is_active=True)
    providers = _providers_with_ratings(service)

    location = browsing_location(request)
    origin = location['point']
    markers = []
    radius = request.GET.get('radius')
    radius = int(radius) if origin and radius in ('1', '3', '5', '10') else None
    for profile in providers:
        marker = provider_marker(profile, service, origin)
        profile.has_pin = bool(marker)
        if marker and (not radius or profile.distance_km <= radius):
            markers.append(marker)

    if radius:
        providers = [p for p in providers if p.distance_km is not None and p.distance_km <= radius]

    sort_by = request.GET.get('sort', 'nearest')

    if sort_by == 'rating':
        providers = sorted(
            providers,
            key=lambda profile: (
                profile.average_rating is not None,
                profile.average_rating or 0
            ),
            reverse=True
        )

    elif sort_by == 'experience':
        providers = sorted(
            providers,
            key=lambda profile: profile.years_experience,
            reverse=True
        )

    else:
        sort_by = 'nearest'

        if origin:
            providers = sorted(providers, key=lambda p: (p.distance_km is None, p.distance_km))

    return render(
        request,
        'customers/provider_list.html',
        {
            'service': service,
            'providers': providers,
            'sort_by': sort_by, 'markers': markers, 'location': location,
            'radius': radius, 'radii': (1, 3, 5, 10),
        }
    )


@login_required
def provider_detail(request, service_id, provider_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    service = get_object_or_404(ServiceListing, pk=service_id, is_active=True)
    profile = get_object_or_404(_providers_with_ratings(service), user_id=provider_id)

    reviews = Review.objects.filter(
        service_request__servicer=profile.user
    ).select_related(
        'service_request__customer'
    ).order_by('-created_at')

    profile.approved_services = profile.offered_services.filter(
        provider_documents__provider=profile,
        provider_documents__status=ProviderServiceDocument.Status.APPROVED,
    ).distinct()

    location = browsing_location(request)
    marker = provider_marker(profile, service, location['point'])
    return render(
        request,
        'customers/provider_detail.html',
        {
            'service': service,
            'profile': profile,
            'reviews': reviews,
            'location': location, 'markers': [marker] if marker else [],
        }
    )


@login_required
def provider_booking_form(request, service_id, provider_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    service, profile = _booking_target(service_id, provider_id)

    return render(
        request,
        'customers/book_provider.html',
        {
            'service': service,
            'profile': profile,
            'location': browsing_location(request),
        }
    )


@login_required
@require_POST
def book_service(request, service_id, provider_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    appointment_date = get_valid_appointment_date(
        request.POST.get('scheduled_date')
    )

    if appointment_date is None:
        return redirect('provider_booking_form', service_id=service_id, provider_id=provider_id)

    service, provider_profile = _booking_target(service_id, provider_id)
    # Working days and hours use local time, even when the submitted value has an offset.
    local_appointment = timezone.localtime(appointment_date)

    appointment_day = local_appointment.strftime('%A')
    appointment_time = local_appointment.time().replace(tzinfo=None)

    if (
        not provider_profile.working_days
        or not provider_profile.working_start_time
        or not provider_profile.working_end_time
    ):
        messages.error(
            request,
            'This provider has not configured their working availability yet.'
        )
        return redirect(
            'provider_booking_form',
            service_id=service_id,
            provider_id=provider_id
        )

    if appointment_day not in provider_profile.working_days:
        messages.error(
            request,
            f'This provider does not work on {appointment_day}.'
        )
        return redirect(
            'provider_booking_form',
            service_id=service_id,
            provider_id=provider_id
        )

    if not (
        provider_profile.working_start_time
        <= appointment_time
        < provider_profile.working_end_time
    ):
        messages.error(
            request,
            'Please select a time within the provider working hours.'
        )
        return redirect(
            'provider_booking_form',
            service_id=service_id,
            provider_id=provider_id
        )

    existing_booking = ServiceRequest.objects.filter(
        servicer=provider_profile.user,
        scheduled_date=appointment_date,
        status__in=['PENDING', 'QUOTED', 'ACCEPTED']
    ).exists()

    if existing_booking:
        messages.error(
            request,
            'This appointment time is already booked. Please choose another time.'
        )
        return redirect(
            'provider_booking_form',
            service_id=service_id,
            provider_id=provider_id
        )
    # Ignore submitted coordinates unless the customer opted in for this booking.
    share = request.POST.get('share_booking_location') == 'on'
    latitude = longitude = None
    if share:
        try:
            latitude, longitude = coordinates(request.POST.get('latitude'), request.POST.get('longitude'))
        except ValueError:
            messages.error(request, 'Choose a valid service pin or turn off pin sharing.')
            return redirect('provider_booking_form', service_id=service_id, provider_id=provider_id)
    service_request = ServiceRequest.objects.create(
        customer=request.user,
        servicer=provider_profile.user,
        service=service,
        status='PENDING',
        address=request.POST.get('address', ''),
        latitude=latitude, longitude=longitude, share_booking_location=share,
        scheduled_date=appointment_date,
        notes=request.POST.get('notes', '')
    )

    for photo in request.FILES.getlist('photos'):
        ServiceRequestPhoto.objects.create(
            service_request=service_request,
            image=photo
        )

    Notification.objects.create(
        recipient=provider_profile.user,
        title='New Service Booking',
        message=(
            f'{request.user.username} has booked your '
            f'{service.name} service.'
        ),
        link=reverse('provider_jobs') + f'?event={service_request.pk}-{service_request.status}#job-{service_request.pk}'
    )

    return redirect('customer_dashboard')


@login_required
@require_POST
def accept_quote(request, request_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    if request.POST.get('payment_method'):
        messages.info(request, 'Accept the quotation first. Payment is due after completion.')
        return redirect('customer_dashboard')
    with transaction.atomic():
        job = get_object_or_404(
            ServiceRequest.objects.select_for_update(), pk=request_id,
            customer=request.user, status='QUOTED', quote_amount__gt=0,
        )
        if job.current_payment:
            messages.info(request, 'An earlier payment is already being processed.')
            return redirect('customer_dashboard')
        job.status = 'ACCEPTED'
        job.save(update_fields=['status'])
        if job.servicer_id:
            Notification.objects.create(
                recipient=job.servicer, title='Quotation Accepted',
                message=f'{request.user.username} accepted your quotation for {job.service.name}.',
                link=reverse('provider_jobs') + f'?event={job.pk}-{job.status}#job-{job.pk}',
            )
    messages.success(request, 'Quotation accepted. Pay after the service is completed.')
    return redirect('customer_dashboard')


def bill_details(job):
    return {
        'service': job.service.name,
        'description': job.quote_explanation,
        'appointment': timezone.localtime(job.scheduled_date).strftime('%d %b %Y, %I:%M %p'),
        'customer': job.customer.get_full_name() or job.customer.username,
        'provider': (job.servicer.get_full_name() or job.servicer.username) if job.servicer else 'Unavailable',
    }


@login_required
@require_GET
@never_cache
def booking_bill(request, request_id):
    job = get_object_or_404(
        ServiceRequest.objects.select_related('service', 'customer', 'servicer'),
        pk=request_id, status='COMPLETED',
    )
    owner = request.user.pk == job.customer_id and request.user.role == 'CUSTOMER'
    staff = request.user.is_staff and request.user.has_perm('customers.view_payment')
    provider = request.user.pk == job.servicer_id and request.user.role == 'SERVICER'
    if request.user.is_blocked or not (owner or staff or provider):
        raise Http404
    payment = job.payments.filter(status=Payment.Status.COMPLETED).first()
    if not payment and not owner:
        raise Http404
    return render(request, 'customers/bill.html', {
        'job': job, 'payment': payment,
        'details': payment.bill_details if payment and payment.bill_details else bill_details(job),
        'amount': payment.amount if payment else job.quote_amount,
        'back': 'customer_dashboard' if owner else 'provider_payments' if provider else 'admin:customers_payment_changelist',
    })


@login_required
@require_POST
@transaction.atomic
def pay_booking(request, request_id):
    if request.user.role != 'CUSTOMER' or request.user.is_blocked:
        raise Http404
    # Lock the booking before checking payment state. A second confirmation
    # must return the first bill without sending either notification again.
    job = get_object_or_404(
        ServiceRequest.objects.select_for_update(), pk=request_id,
        customer=request.user, status='COMPLETED', quote_amount__gt=0,
    )
    if request.POST.get('payment_method') != Payment.Method.CASH:
        return HttpResponseBadRequest('Confirm cash payment from the bill summary.')
    link = reverse('booking_bill', args=[job.pk])
    if job.payments.filter(status=Payment.Status.COMPLETED).exists():
        return redirect(link)
    if job.payments.exclude(method=Payment.Method.CASH).filter(
        status__in=[Payment.Status.PENDING, Payment.Status.INITIATED],
    ).exists():
        messages.error(request, 'An earlier payment needs administrator review before you pay again.')
        return redirect(link)

    # Reuse an unpaid cash record created under the previous checkout flow.
    payment = job.payments.filter(
        method=Payment.Method.CASH, status__in=[Payment.Status.PENDING, Payment.Status.INITIATED],
    ).first() or Payment(service_request=job, method=Payment.Method.CASH)
    if payment.pk and payment.amount != job.quote_amount:
        messages.error(request, 'The amount has changed. Please contact the administrator.')
        return redirect(link)
    payment.status = Payment.Status.COMPLETED
    payment.completed_at = timezone.now()
    payment.bill_details = bill_details(job)
    payment.save()
    for recipient_id in (job.customer_id, job.servicer_id):
        if recipient_id:
            Notification.objects.create(
                recipient_id=recipient_id, title='Cash bill ready',
                message=f'Bill KS-{payment.pk} · {job.service.name} · NPR {payment.amount}. Customer confirmed cash payment.',
                link=link,
            )
    return redirect(link)


@login_required
@require_POST
@transaction.atomic
def reject_quote(request, request_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    service_request = get_object_or_404(
        ServiceRequest.objects.select_for_update(),
        id=request_id,
        customer=request.user,
        status='QUOTED'
    )

    service_request.status = 'REJECTED'
    service_request.save(update_fields=['status'])

    if service_request.servicer:
        Notification.objects.create(
            recipient=service_request.servicer,
            title='Quotation Rejected',
            message=(
                f'{request.user.username} rejected your quotation '
                f'for {service_request.service.name}.'
            ),
            link='/servicers/dashboard/'
        )

    return redirect('customer_dashboard')

@login_required
@require_POST
def submit_review(request, request_id):
    if request.user.role != 'CUSTOMER':
        return redirect('home')

    service_request = get_object_or_404(
        ServiceRequest,
        id=request_id,
        customer=request.user,
        status='COMPLETED'
    )

    rating = request.POST.get('rating')
    feedback = request.POST.get('feedback')

    if rating and feedback:
        Review.objects.update_or_create(
            service_request=service_request,
            defaults={
                'rating': rating,
                'feedback': feedback
            }
        )

    return redirect('customer_dashboard')
