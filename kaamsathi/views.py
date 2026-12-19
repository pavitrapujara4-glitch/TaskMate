import logging
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.mail import EmailMessage
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET

from .forms import ContactForm

logger = logging.getLogger(__name__)
CONTACT_SUPPORT_EMAIL = 'evapujara@gmail.com'


def contact_view(request):
    initial = {}
    if request.user.is_authenticated:
        initial = {
            'full_name': request.user.get_full_name().strip() or request.user.get_username(),
            'email': request.user.email or '',
        }
    form = ContactForm(request.POST if request.method == 'POST' else None, initial=initial)

    if request.method == 'POST' and form.is_valid():
        now = time.time()
        last_sent = request.session.get('contact_last_sent_at', 0)
        if isinstance(last_sent, (int, float)) and now - last_sent < 30:
            form.add_error(None, 'Please wait a little before sending another message.')
        else:
            cleaned = form.cleaned_data
            body = '\n'.join((
                'Name: ' + cleaned['full_name'],
                'Email: ' + cleaned['email'],
                'Subject: ' + cleaned['subject'],
                '',
                cleaned['message'],
            ))
            try:
                email_message = EmailMessage(
                    subject='KaamSathi contact: ' + cleaned['subject'],
                    body=body,
                    from_email=settings.DEFAULT_FROM_EMAIL or settings.EMAIL_HOST_USER or None,
                    to=[CONTACT_SUPPORT_EMAIL],
                    reply_to=[cleaned['email']],
                )
                sent_count = email_message.send(fail_silently=False)
                if sent_count != 1:
                    raise RuntimeError('Contact email backend did not send a message.')
            except Exception:
                logger.exception('Unable to send a KaamSathi contact message.')
                messages.error(request, 'We could not send your message right now. Please try again later.')
            else:
                request.session['contact_last_sent_at'] = now
                messages.success(request, 'Your message has been sent. Thank you for contacting KaamSathi.')
                return redirect('contact_us')

    return render(request, 'contact.html', {'contact_form': form})


@staff_member_required
@require_GET
def customer_portal_preview(request):
    return render(request, 'customers/dashboard.html', {
        'preview_mode': True,
        'greeting_name': 'Alex',
        'services': [
            {
                'id': 0,
                'name': 'Plumbing',
                'description': 'Demo service for previewing the customer marketplace.',
            },
            {
                'id': 0,
                'name': 'Home Cleaning',
                'description': 'Demo service for previewing the customer marketplace.',
            },
        ],
        'history': [],
        'total_bookings': 0,
        'active_bookings': 0,
        'completed_bookings': 0,
        'cancelled_bookings': 0,
        'booking_statuses': [],
    })


@staff_member_required
@require_GET
def customer_profile_preview(request):
    return render(request, 'customers/customer_profile.html', {
        'preview_mode': True,
        'customer_display_user': {
            'profile_picture': None,
            'username': 'demo-customer',
            'get_full_name': 'Alex Morgan',
            'email': 'alex@example.test',
            'phone_number': '9800000000',
            'location_address': 'Kathmandu, Nepal',
        },
    })


@staff_member_required
@require_GET
def provider_portal_preview(request, section='dashboard'):
    preview_user = {
        'get_full_name': 'Taylor Green',
        'full_name': 'Taylor Green',
        'username': 'demo-provider',
        'email': 'provider@example.test',
        'phone_number': '9800000000',
        'location_address': 'Thamel, Kathmandu',
        'latitude': 27.7172,
        'longitude': 85.3240,
    }
    profile = {
        'application_status': 'PENDING',
        'application_rejection_reason': '',
        'get_application_status_display': 'Pending review',
        'professional_title': 'Home Services Professional',
        'city': 'Kathmandu',
        'service_area': 'Kathmandu Valley',
        'bio': 'A sample provider profile for previewing the provider portal.',
        'years_experience': 5,
        'skills': 'Plumbing, home maintenance',
        'working_days': ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday'],
        'working_start_time': None,
        'working_end_time': None,
    }
    context = {
        'preview_mode': True,
        'provider_display_user': preview_user,
        'profile': profile,
        'active_page': section,
    }

    if section == 'dashboard':
        context.update({
            'greeting_name': 'Demo Provider',
            'profile_completion': 90,
            'total_bookings': 2,
            'active_bookings': 1,
            'review_count': 1,
            'average_rating': 4.8,
            'job_statuses': [
                {'label': 'Accepted', 'count': 1, 'percentage': 50},
                {'label': 'Completed', 'count': 1, 'percentage': 50},
            ],
            'recent_activity': [
                {
                    'title': 'Plumbing booking',
                    'detail': 'Accepted · Demo Customer',
                    'date': timezone.now(),
                },
                {
                    'title': '5-star customer review',
                    'detail': 'Great service and communication.',
                    'date': timezone.now(),
                },
            ],
        })
        template_name = 'servicers/dashboard.html'
    elif section == 'profile':
        context.update({
            'service_documents': [{
                'service': {'name': 'Plumbing'},
                'status': 'PENDING',
                'get_status_display': 'Pending review',
                'pk': 1,
                'rejection_reason': '',
            }],
            'verification_documents': [],
        })
        template_name = 'servicers/provider_profile.html'
    elif section == 'jobs':
        context.update({
            'application_approved': True,
            'assigned_jobs': [],
        })
        template_name = 'servicers/provider_jobs.html'
    elif section == 'reviews':
        context['reviews'] = [{
            'service_request': {
                'service': {'name': 'Plumbing'},
                'customer': {'username': 'Demo Customer'},
            },
            'rating': 5,
            'feedback': 'Great service and communication.',
        }]
        template_name = 'servicers/provider_reviews.html'
    elif section == 'location':
        template_name = 'servicers/provider_location.html'
    else:
        raise Http404('Provider preview section not found.')

    return render(request, template_name, context)


@staff_member_required
@require_GET
def login_page_preview(request):
    return render(request, 'users/login.html', {
        'form': AuthenticationForm(request),
        'preview_mode': True,
    })
