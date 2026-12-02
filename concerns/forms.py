from io import BytesIO

from django import forms
from PIL import Image, ImageOps

from .models import ConcernReport

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 20_000_000
MAX_PHOTO_DIMENSION = 1280


def sanitize_concern_photo(upload):
    if upload.size > MAX_PHOTO_BYTES:
        raise forms.ValidationError("Choose an image no larger than 5 MB.")
    try:
        with Image.open(upload, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_PHOTO_PIXELS:
                raise forms.ValidationError("Choose an image under 20 megapixels.")
            cleaned = ImageOps.exif_transpose(image).convert("RGB")
            cleaned.thumbnail((MAX_PHOTO_DIMENSION, MAX_PHOTO_DIMENSION), Image.Resampling.LANCZOS)
            output = BytesIO()
            cleaned.save(output, format="JPEG", quality=85)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise forms.ValidationError("Upload a valid JPG, PNG, or WebP photo.") from error
    data = output.getvalue()
    if not data:
        raise forms.ValidationError("Upload a valid JPG, PNG, or WebP photo.")
    return data


class ConcernReportForm(forms.ModelForm):
    photo = forms.FileField(
        label="Photo attachment",
        required=True,
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="Attach a clear JPG, PNG, or WebP photo of the issue (up to 5\u00a0MB).",
        error_messages={
            "required": "Attach at least one photo of the community concern so barangay staff can verify the report."
        },
    )

    class Meta:
        model = ConcernReport
        fields = ("category", "location_tag", "description")
        labels = {
            "category": "Concern category",
            "location_tag": "Location tag",
            "description": "Issue description",
        }
        help_texts = {
            "category": "Select the category that best describes the community issue.",
            "location_tag": "Specify the purok, street, or nearby landmark (for example, Purok 3 near the covered court).",
            "description": "Explain what happened, when you noticed it, and any safety hazards for residents.",
        }
        widgets = {
            "category": forms.Select(),
            "location_tag": forms.TextInput(
                attrs={
                    "placeholder": "e.g., Purok 3, Corner Rizal St. near Basketball Court…",
                    "maxlength": "255",
                    "autocomplete": "off",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "Describe the community concern in detail so barangay staff can dispatch the right team…",
                    "maxlength": "1500",
                    "autocomplete": "off",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        self.fields["category"].choices = [
            ("", "Select a concern category"),
            *ConcernReport.Category.choices,
        ]
        if self.instance and self.instance.pk:
            self.fields["photo"].required = False
            self.fields["photo"].help_text = (
                "Leave blank to keep your existing photo, or choose a replacement JPG, PNG, or WebP image (up to 5\u00a0MB)."
            )

    def clean_location_tag(self):
        location = " ".join(self.cleaned_data.get("location_tag", "").replace("\x00", "").split())
        if len(location) < 3 or sum(ch.isalnum() for ch in location) < 2:
            raise forms.ValidationError(
                "Enter a clear location tag (at least 3 characters, such as a purok or street name)."
            )
        if len(location) > 255:
            raise forms.ValidationError("Location tag must be 255 characters or fewer.")
        return location

    def clean_description(self):
        raw = self.cleaned_data.get("description", "").replace("\x00", "").strip()
        normalized = " ".join(raw.split())
        if len(normalized) < 10 or sum(ch.isalnum() for ch in normalized) < 5:
            raise forms.ValidationError(
                "Describe the concern in at least 10 characters so barangay staff can take action."
            )
        if len(raw) > 1500:
            raise forms.ValidationError("Description must be 1,500 characters or fewer.")
        return raw

    def clean_photo(self):
        upload = self.cleaned_data.get("photo")
        if upload is None:
            if self.instance and self.instance.pk:
                return None
            raise forms.ValidationError(
                "Attach at least one photo of the community concern so barangay staff can verify the report."
            )
        return sanitize_concern_photo(upload)

    def clean(self):
        cleaned_data = super().clean()
        if self.instance.pk and self.instance.status != ConcernReport.Status.PENDING:
            raise forms.ValidationError(
                f"Reports marked {self.instance.status} can no longer be edited."
            )
        return cleaned_data


class ConcernReportReviewForm(forms.ModelForm):
    class Meta:
        model = ConcernReport
        fields = ("status", "staff_remarks")
        labels = {
            "status": "New status",
            "staff_remarks": "Staff remarks",
        }
        help_texts = {
            "status": "Choose the next resolution stage allowed for this concern report.",
            "staff_remarks": "Required when dismissing a report. Share dispatch updates or resolution details for the resident.",
        }
        widgets = {
            "status": forms.Select(),
            "staff_remarks": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "e.g., Barangay maintenance team dispatched to Purok 3…",
                    "maxlength": "1000",
                    "autocomplete": "off",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        allowed = self.instance.allowed_next_statuses if self.instance and self.instance.pk else ()
        self.fields["status"].choices = [
            ("", "Select next status"),
            *[(value, value) for value in allowed],
        ]
        if not self.is_bound and self.instance and self.instance.pk:
            self.initial["staff_remarks"] = ""

    def clean_staff_remarks(self):
        remarks = self.cleaned_data.get("staff_remarks", "").replace("\x00", "").strip()
        if len(remarks) > 1000:
            raise forms.ValidationError("Staff remarks must be 1,000 characters or fewer.")
        return remarks

    def clean(self):
        cleaned_data = super().clean()
        new_status = cleaned_data.get("status")
        remarks = cleaned_data.get("staff_remarks", "")
        normalized_remarks = " ".join(remarks.split())

        if self.instance.pk and new_status:
            if not self.instance.can_transition_to(new_status):
                self.add_error(
                    "status",
                    f"Cannot change status from {self.instance.status} to {new_status}.",
                )
            if new_status == ConcernReport.Status.DISMISSED and (
                len(normalized_remarks) < 5
                or sum(ch.isalnum() for ch in normalized_remarks) < 3
            ):
                self.add_error(
                    "staff_remarks",
                    "Provide a clear reason (at least 5 characters) when dismissing a concern report.",
                )
        return cleaned_data
