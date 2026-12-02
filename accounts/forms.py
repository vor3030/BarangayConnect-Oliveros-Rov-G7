import re
from io import BytesIO

from django import forms
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm, UserChangeForm, UsernameField
from django.forms import ModelForm
from PIL import Image, ImageOps

from .models import User

CONTACT_NUMBER_RE = re.compile(r"^[+\d\s\-().]+$")


class UniqueEmailMixin:
    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            self.add_error("email", "An account already uses this email address.")
        return email


class ProfileDetailsValidationMixin:
    def clean_full_name(self):
        full_name = " ".join(self.cleaned_data.get("full_name", "").split())
        if len(full_name) < 2 or sum(ch.isalpha() for ch in full_name) < 2:
            raise forms.ValidationError("Enter your full name using at least 2 letters.")
        return full_name

    def clean_contact_number(self):
        contact = " ".join(self.cleaned_data.get("contact_number", "").split())
        if not contact:
            return ""
        digits = "".join(ch for ch in contact if ch.isdigit())
        if not CONTACT_NUMBER_RE.match(contact) or not (7 <= len(digits) <= 15):
            raise forms.ValidationError(
                "Enter a valid phone number containing 7 to 15 digits."
            )
        return contact


class RegistrationForm(UniqueEmailMixin, ProfileDetailsValidationMixin, BaseUserCreationForm):
    class Meta:
        model = User
        fields = ("full_name", "username", "email", "contact_number")

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        self.fields["full_name"].widget.attrs.update({
            "autocomplete": "name",
            "placeholder": "e.g., Maria Clara Santos…",
        })
        self.fields["username"].help_text = "Letters, numbers, or @ . + - _ only."
        self.fields["username"].widget.attrs.update({
            "autocomplete": "username",
            "autocapitalize": "none",
            "spellcheck": "false",
            "placeholder": "e.g., maria.santos…",
        })
        self.fields["email"].widget.attrs.update({
            "autocomplete": "email",
            "spellcheck": "false",
            "placeholder": "e.g., maria@example.com…",
        })
        self.fields["contact_number"].widget = forms.TextInput(attrs={
            "type": "tel",
            "inputmode": "tel",
            "autocomplete": "tel",
            "placeholder": "e.g., 0917 123 4567…",
        })
        self.fields["password1"].help_text = "Use at least 8 characters and avoid common or all-numeric passwords."
        self.fields["password1"].widget.attrs.update({"autocomplete": "new-password"})
        self.fields["password2"].help_text = "Re-enter the same password to confirm."
        self.fields["password2"].widget.attrs.update({"autocomplete": "new-password"})

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            self.add_error("username", "This username is already taken.")
        return username


class LoginForm(AuthenticationForm):
    username = UsernameField(
        label="Email or username",
        widget=forms.TextInput(attrs={
            "autocomplete": "username",
            "autocapitalize": "none",
            "spellcheck": "false",
            "placeholder": "e.g., maria@example.com…",
        }),
    )

    error_messages = {
        "invalid_login": "Enter a valid email address or username and password.",
        "inactive": "This account is inactive.",
    }

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        self.fields["password"].widget.attrs.update({"autocomplete": "current-password"})


class ProfileForm(UniqueEmailMixin, ProfileDetailsValidationMixin, ModelForm):
    photo = forms.FileField(
        label="Profile photo",
        required=False,
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp"}
        ),
        help_text="Choose a JPG, PNG, or WebP image up to 5\u00a0MB.",
    )

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        self.fields["full_name"].widget.attrs.update({"autocomplete": "name"})
        self.fields["email"].widget.attrs.update({
            "autocomplete": "email",
            "spellcheck": "false",
        })
        self.fields["contact_number"].widget = forms.TextInput(attrs={
            "type": "tel",
            "inputmode": "tel",
            "autocomplete": "tel",
            "placeholder": "e.g., 0917 123 4567…",
        })

    def clean_photo(self):
        upload = self.cleaned_data["photo"]
        if upload is False:
            return False
        if upload is None:
            return None
        if upload.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Choose an image no larger than 5 MB.")

        try:
            with Image.open(upload, formats=["JPEG", "PNG", "WEBP"]) as image:
                if image.width * image.height > 20_000_000:
                    raise forms.ValidationError("Choose an image under 20 megapixels.")
                photo = ImageOps.fit(
                    ImageOps.exif_transpose(image).convert("RGB"),
                    (256, 256),
                    Image.Resampling.LANCZOS,
                )
                output = BytesIO()
                photo.save(output, format="JPEG", quality=85)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise forms.ValidationError("Upload a valid JPG, PNG, or WebP image.") from error
        return output.getvalue()

    class Meta:
        model = User
        fields = ("full_name", "email", "contact_number")


class AdminUserChangeForm(UniqueEmailMixin, UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
