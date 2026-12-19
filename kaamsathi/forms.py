from django import forms


class ContactForm(forms.Form):
    full_name = forms.CharField(
        max_length=120,
        label='Full name',
        widget=forms.TextInput(attrs={
            'autocomplete': 'name',
            'class': 'form-control',
            'placeholder': 'Your name',
        }),
    )
    email = forms.EmailField(
        max_length=254,
        label='Email address',
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'class': 'form-control',
            'placeholder': 'Enter your email address',
        }),
    )
    subject = forms.CharField(
        max_length=160,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'What can we help with?',
        }),
    )
    message = forms.CharField(
        max_length=5000,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 6,
            'placeholder': 'Share a few details so we can point you in the right direction.',
        }),
    )
    website = forms.CharField(required=False, widget=forms.HiddenInput())

    def clean_website(self):
        website = self.cleaned_data.get('website', '').strip()
        if website:
            raise forms.ValidationError('Unable to accept this submission. Please try again.')
        return website
