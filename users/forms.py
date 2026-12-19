from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


def phone_number_field(*, required):
    return forms.RegexField(
        required=required,
        regex=r'\A[0-9]{10}\Z',
        min_length=10,
        max_length=10,
        error_messages={
            'invalid': 'Enter exactly 10 digits.',
            'min_length': 'Enter exactly 10 digits.',
            'max_length': 'Enter exactly 10 digits.',
        },
        widget=forms.TextInput(attrs={
            'autocomplete': 'tel',
            'inputmode': 'numeric',
            'maxlength': '10',
            'minlength': '10',
            'pattern': '[0-9]{10}',
            'placeholder': '10-digit phone number',
        }),
        label='Phone number',
    )


class CustomUserCreationForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=tuple(
            choice for choice in User.ROLE_CHOICES
            if choice[0] != 'ADMIN'
        )
    )
    phone_number = phone_number_field(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            'username',
            'email',
            'role',
            'phone_number'
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].help_text = 'Choose a username you can remember.'
        self.fields['username'].widget.attrs['placeholder'] = 'Choose a username'
        self.fields['password1'].help_text = (
            'Use 5-8 characters, including one number and one special character.'
        )
        self.fields['password2'].help_text = 'Enter the same password again.'
        for field_name in ('password1', 'password2'):
            self.fields[field_name].widget.attrs.update({
                'maxlength': '8',
                'minlength': '5',
            })
