import re

from django import forms
from django.db.models import Q

from services.models import Category, ServiceListing
from .models import ProviderProfile
from .validators import validate_profile_image, validate_verification_document


DOCUMENT_ACCEPT = '.pdf,.jpg,.jpeg,.png'


class ProviderProfileForm(forms.ModelForm):
    full_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False)
    phone_number = forms.CharField(
        max_length=10,
        required=False,
        widget=forms.TextInput(attrs={
            'autocomplete': 'tel',
            'inputmode': 'numeric',
            'maxlength': '10',
            'pattern': '[0-9]{10}',
        }),
    )
    offered_services = forms.ModelMultipleChoiceField(
        queryset=ServiceListing.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label='Services you are qualified to provide',
    )

    class Meta:
        model = ProviderProfile
        fields = (
            'professional_title',
            'city',
            'profile_photo',
            'offered_services',
        )
        widgets = {
            'professional_title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Example: Professional electrician',
                'autocomplete': 'organization-title',
            }),
            'city': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'City',
                'autocomplete': 'address-level2',
            }),
            'profile_photo': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png',
            }),
        }

    def __init__(self, *args, require_service_documents=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.require_service_documents = require_service_documents
        self.fields['full_name'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'name',
            'placeholder': 'Full name',
        })
        self.fields['email'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'email',
            'placeholder': 'Email address',
        })
        self.fields['phone_number'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': '10-digit phone number',
        })

        self.user = self.instance.user if self.instance and self.instance.pk else None
        current_services = (
            self.instance.offered_services.values_list('pk', flat=True)
            if self.instance and self.instance.pk
            else []
        )
        self.services = list(
            ServiceListing.objects.filter(
                Q(is_active=True) | Q(pk__in=current_services)
            ).select_related('category').order_by('name')
        )
        self.fields['offered_services'].queryset = ServiceListing.objects.filter(
            pk__in=[service.pk for service in self.services]
        )
        selected_values = self['offered_services'].value() or []
        selected_ids = {
            str(getattr(value, 'pk', value))
            for value in selected_values
        }
        self.service_options = [
            {
                'service': service,
                'selected': str(service.pk) in selected_ids,
            }
            for service in self.services
        ]
        self.categories = list(Category.objects.order_by('name'))

        if self.user:
            self.initial.setdefault(
                'full_name',
                self.user.get_full_name().strip() or self.user.username,
            )
            self.initial.setdefault('email', self.user.email)
            self.initial.setdefault('phone_number', self.user.phone_number or '')

        if 'profile_photo' in self.fields:
            self.fields['profile_photo'].validators.append(validate_profile_image)

        service_documents = {
            item.service_id: item
            for item in self.instance.service_documents.all()
        } if self.instance and self.instance.pk else {}
        self.service_document_rows = []
        for service in self.services:
            name = f'service_document_{service.pk}'
            remove_name = f'remove_service_document_{service.pk}'
            existing_document = service_documents.get(service.pk)
            self.fields[name] = forms.FileField(
                required=False,
                label=f'Supporting document for {service.name}',
                validators=[validate_verification_document],
                widget=forms.FileInput(attrs={
                    'class': 'form-control',
                    'accept': DOCUMENT_ACCEPT,
                    'data-private-document-input': 'true',
                }),
            )
            self.fields[remove_name] = forms.BooleanField(required=False)
            self.service_document_rows.append((
                service,
                self[name],
                self[remove_name],
                existing_document,
            ))

        raw_names = self.data.getlist('custom_service_names') if self.is_bound else []
        raw_categories = (
            self.data.getlist('custom_service_categories')
            if self.is_bound
            else []
        )
        self.custom_service_rows = []
        self.custom_service_specs = []
        for index, raw_name in enumerate(raw_names):
            name = raw_name.strip()
            category_id = raw_categories[index] if index < len(raw_categories) else ''
            field_name = f'custom_service_document_{index}'
            self.fields[field_name] = forms.FileField(
                required=False,
                label=f'Supporting document for {name or "new service"}',
                validators=[validate_verification_document],
                widget=forms.FileInput(attrs={
                    'class': 'form-control',
                    'accept': DOCUMENT_ACCEPT,
                    'data-private-document-input': 'true',
                }),
            )
            category = next(
                (item for item in self.categories if str(item.pk) == category_id),
                None,
            )
            self.custom_service_rows.append({
                'index': index,
                'name': name,
                'category_id': category_id,
                'category_name': category.name if category else '',
                'document_field': self[field_name],
            })

        ordered_fields = [
            'full_name',
            'email',
            'phone_number',
            'professional_title',
            'offered_services',
            'city',
            'profile_photo',
        ]
        for index in range(len(raw_names)):
            ordered_fields.append(f'custom_service_document_{index}')
        for service in self.services:
            ordered_fields.extend((
                f'service_document_{service.pk}',
                f'remove_service_document_{service.pk}',
            ))
        self.order_fields(ordered_fields)

    def clean(self):
        cleaned_data = super().clean()
        phone_number = cleaned_data.get('phone_number') or ''
        if phone_number and not re.fullmatch(r'[0-9]{10}', phone_number):
            self.add_error('phone_number', 'Enter exactly 10 digits.')

        selected_services = list(cleaned_data.get('offered_services') or [])
        selected_ids = {service.pk for service in selected_services}
        selected_names = {service.name.casefold() for service in selected_services}
        service_documents = {
            item.service_id: item
            for item in self.instance.service_documents.all()
        } if self.instance and self.instance.pk else {}

        for service, file_field, remove_field, existing_document in self.service_document_rows:
            uploaded_file = cleaned_data.get(file_field.name)
            remove_existing = cleaned_data.get(remove_field.name, False)
            has_existing_file = existing_document and not remove_existing
            if (
                self.require_service_documents
                and service.pk in selected_ids
                and not uploaded_file
                and not has_existing_file
            ):
                self.add_error(
                    file_field.name,
                    'Upload a separate supporting document for this selected service.',
                )

        raw_names = self.data.getlist('custom_service_names') if self.is_bound else []
        raw_categories = (
            self.data.getlist('custom_service_categories')
            if self.is_bound
            else []
        )
        if len(raw_names) > 10:
            self.add_error(None, 'Add no more than 10 custom services at a time.')

        self.custom_service_specs = []
        seen_names = set(selected_names)
        categories_by_id = {str(category.pk): category for category in self.categories}
        for index, raw_name in enumerate(raw_names[:10]):
            name = raw_name.strip()
            field_name = f'custom_service_document_{index}'
            category_id = raw_categories[index] if index < len(raw_categories) else ''
            if not name or len(name) > 150:
                self.add_error(None, 'Enter a service name of 1 to 150 characters.')
                continue
            normalized_name = name.casefold()
            if normalized_name in seen_names:
                self.add_error(None, f'{name} is already selected.')
                continue
            seen_names.add(normalized_name)

            category = categories_by_id.get(category_id)
            if not category:
                self.add_error(None, f'Choose a category for {name}.')
                continue
            if ServiceListing.objects.filter(name__iexact=name).exists():
                self.add_error(
                    None,
                    f'{name} already exists in the service catalogue. Select it from the list if available.',
                )
                continue
            if (
                self.require_service_documents
                and not cleaned_data.get(field_name)
            ):
                self.add_error(
                    field_name,
                    'Upload a supporting document for this service.',
                )
            self.custom_service_specs.append({
                'index': index,
                'name': name,
                'category': category,
                'document_field_name': field_name,
            })

        if self.require_service_documents:
            if not selected_ids and not self.custom_service_specs:
                self.add_error(
                    'offered_services',
                    'Select or add at least one service before submitting.',
                )
            required_values = {
                'full_name': 'Enter your full name.',
                'email': 'Enter your email address.',
                'phone_number': 'Enter your 10-digit phone number.',
                'city': 'Enter your city.',
                'professional_title': 'Enter your professional title.',
            }
            for field_name, error in required_values.items():
                if not cleaned_data.get(field_name):
                    self.add_error(field_name, error)

        return cleaned_data

    def save_custom_services(self):
        services = []
        for spec in self.custom_service_specs:
            service = ServiceListing.objects.create(
                category=spec['category'],
                name=spec['name'],
                description=f'{spec["name"]} services from verified local providers.',
                is_active=False,
                is_provider_submitted=True,
            )
            spec['service'] = service
            services.append(service)
        return services

    def save_user(self):
        if not self.user:
            return
        user = self.user
        name_parts = (self.cleaned_data.get('full_name') or '').strip().split(maxsplit=1)
        user.first_name = name_parts[0] if name_parts else ''
        user.last_name = name_parts[1] if len(name_parts) > 1 else ''
        user.email = self.cleaned_data.get('email') or ''
        user.phone_number = self.cleaned_data.get('phone_number') or ''
        user.save(update_fields=(
            'first_name',
            'last_name',
            'email',
            'phone_number',
        ))


class AvailabilityForm(forms.ModelForm):
    working_days = forms.MultipleChoiceField(
        choices=[(day, day) for day in (
            'Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday',
        )],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    class Meta:
        model = ProviderProfile
        fields = ('working_days', 'working_start_time', 'working_end_time')
        widgets = {
            field: forms.TimeInput(format='%H:%M', attrs={'type': 'time', 'class': 'form-control'})
            for field in ('working_start_time', 'working_end_time')
        }

    def clean(self):
        data = super().clean()
        if not data.get('working_days'):
            data['working_start_time'] = data['working_end_time'] = None
        elif not data.get('working_start_time') or not data.get('working_end_time'):
            raise forms.ValidationError('Choose both start and end times.')
        elif data['working_start_time'] >= data['working_end_time']:
            raise forms.ValidationError('End time must be later than start time.')
        return data
