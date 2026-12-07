from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User


class CitizenRegistrationForm(UserCreationForm):

    email = forms.EmailField(required=True)

    phone = forms.CharField(
        max_length=15,
        required=True
    )

    address = forms.CharField(
        widget=forms.Textarea(attrs={
            'rows': 3
        }),
        required=True
    )

    class Meta:
        model = User

        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'phone',
            'address',
            'password1',
            'password2',
        ]

    def save(self, commit=True):

        user = super().save(commit=False)

        user.email = self.cleaned_data['email']
        user.phone = self.cleaned_data['phone']
        user.address = self.cleaned_data['address']

        user.role = 'CITIZEN'

        if commit:
            user.save()

        return user


class CitizenProfileForm(forms.ModelForm):

    class Meta:
        model = User

        fields = [
            'first_name',
            'last_name',
            'email',
            'phone',
            'address',
            'profile_image',
        ]

        widgets = {
            'first_name': forms.TextInput(attrs={
                'placeholder': 'Enter first name'
            }),

            'last_name': forms.TextInput(attrs={
                'placeholder': 'Enter last name'
            }),

            'email': forms.EmailInput(attrs={
                'placeholder': 'Enter email address'
            }),

            'phone': forms.TextInput(attrs={
                'placeholder': 'Enter phone number'
            }),

            'address': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter your address'
            }),
        }