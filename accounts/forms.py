"""Authentication and profile forms.

The user model's ``USERNAME_FIELD`` is ``email``, so the login form posts
``email`` + ``password`` and authenticates with ``authenticate(username=...)``
— Django's ModelBackend still keys on the value of ``USERNAME_FIELD``.

``ProfileForm`` (G4) edits the two self-service fields only; e-mail is the login
identifier and is shown read-only in the template.
"""

from django import forms
from django.contrib.auth import authenticate

from .models import User


class LoginForm(forms.Form):
    """Email/password login. Widgets carry the ``.field`` component hooks."""

    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(
            attrs={
                "class": "field__input",
                "autocomplete": "email",
                "placeholder": "you@company.com",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "field__input",
                "autocomplete": "current-password",
            }
        ),
    )

    def get_user(self, request=None):
        """Return the authenticated user for valid credentials, else ``None``.

        ``authenticate`` also rejects inactive accounts (ModelBackend's
        ``user_can_authenticate``), so the view can use one generic message.
        """
        email = self.cleaned_data.get("email")
        password = self.cleaned_data.get("password")
        if not email or not password:
            return None
        return authenticate(request, username=email, password=password)


class ProfileForm(forms.ModelForm):
    """Self-service profile edit (G4): name and phone only."""

    class Meta:
        model = User
        fields = ["name", "phone"]
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "field__input",
                    "autocomplete": "name",
                }
            ),
            "phone": forms.TextInput(
                attrs={
                    "class": "field__input",
                    "autocomplete": "tel",
                    "inputmode": "tel",
                    "placeholder": "+880 1700 000000",
                }
            ),
        }