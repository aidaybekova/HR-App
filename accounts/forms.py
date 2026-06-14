from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.utils.translation import gettext_lazy as _
from .models import User


class RegisterForm(UserCreationForm):
    email = forms.EmailField(label=_('Email'), widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'you@example.com'}))
    first_name = forms.CharField(label=_('First name'), max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    last_name = forms.CharField(label=_('Last name'), max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))

    class Meta:
        model = User
        fields = ('email', 'first_name', 'last_name', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password1'].widget.attrs.update({'class': 'form-control'})
        self.fields['password2'].widget.attrs.update({'class': 'form-control'})
        self.fields['password1'].label = _('Password')
        self.fields['password2'].label = _('Confirm password')


class ProfileForm(forms.ModelForm):
    # Declared explicitly so the <input type="date"> always renders and parses in
    # HTML5 ISO format (YYYY-MM-DD), independent of the active locale's date format.
    # Without this the value attribute is emitted in the localized format, which the
    # native date picker can't bind (showing a garbage date like 07/06/0004) and which
    # fails validation on submit, so the field never saves.
    date_of_birth = forms.DateField(
        label=_('Date of birth'),
        required=False,
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'class': 'profile-input', 'type': 'date'}),
        input_formats=['%Y-%m-%d'],
    )

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'phone', 'date_of_birth', 'department', 'position', 'address', 'bio', 'university', 'avatar')
        widgets = {
            'first_name':    forms.TextInput(attrs={'class': 'profile-input'}),
            'last_name':     forms.TextInput(attrs={'class': 'profile-input'}),
            'phone':         forms.TextInput(attrs={'class': 'profile-input', 'placeholder': '+998 90 000 0000'}),
            'department':    forms.TextInput(attrs={'class': 'profile-input'}),
            'position':      forms.TextInput(attrs={'class': 'profile-input'}),
            'address':       forms.TextInput(attrs={'class': 'profile-input'}),
            'bio':           forms.Textarea(attrs={'class': 'profile-input', 'rows': 3, 'style': 'resize:vertical;'}),
            'university':    forms.TextInput(attrs={'class': 'profile-input'}),
            'avatar':        forms.ClearableFileInput(attrs={'class': 'profile-file-input'}),
        }


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label=_('Email'), widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'you@example.com'}))
    password = forms.CharField(label=_('Password'), widget=forms.PasswordInput(attrs={'class': 'form-control'}))
