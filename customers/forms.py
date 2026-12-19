from django import forms

from users.forms import phone_number_field
from users.models import User


class CustomerProfileForm(forms.ModelForm):
    phone_number = phone_number_field(required=False)

    class Meta:
        model = User
        fields = (
            'first_name',
            'last_name',
            'email',
            'phone_number',
            'location_address',
        )
        widgets = {
            'first_name': forms.TextInput(attrs={
                'autocomplete': 'given-name',
                'placeholder': 'First name',
            }),
            'last_name': forms.TextInput(attrs={
                'autocomplete': 'family-name',
                'placeholder': 'Last name',
            }),
            'email': forms.EmailInput(attrs={
                'autocomplete': 'email',
                'placeholder': 'Email address',
            }),
            'location_address': forms.Textarea(attrs={
                'autocomplete': 'street-address',
                'rows': 2,
                'placeholder': 'Your address',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
