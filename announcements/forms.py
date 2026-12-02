from django import forms

from .models import Announcement


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ("title", "category", "is_pinned", "content")
        labels = {
            "title": "Announcement headline",
            "category": "Category",
            "is_pinned": "Pin to top of announcements feed",
            "content": "Announcement details",
        }
        help_texts = {
            "title": "Keep the headline clear and concise (5 to 150 characters).",
            "category": "Choose the advisory category to help residents filter notices.",
            "is_pinned": "Pinned notices stay highlighted at the top for urgent advisories or schedules.",
            "content": "Include dates, venues, requirements, or contact instructions for residents.",
        }
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "e.g., Barangay Hall Schedule & Free Medical Mission…",
                    "maxlength": "150",
                    "autocomplete": "off",
                }
            ),
            "category": forms.Select(),
            "content": forms.Textarea(
                attrs={
                    "rows": 7,
                    "placeholder": "Write the full barangay announcement for residents…",
                    "maxlength": "4000",
                    "autocomplete": "off",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)

    def clean_title(self):
        title = " ".join(self.cleaned_data.get("title", "").replace("\x00", "").split())
        if len(title) < 5 or sum(ch.isalnum() for ch in title) < 3:
            raise forms.ValidationError(
                "Enter an announcement headline using at least 5 characters."
            )
        if len(title) > 150:
            raise forms.ValidationError("Headline must be 150 characters or fewer.")
        return title

    def clean_content(self):
        raw = self.cleaned_data.get("content", "").replace("\x00", "").strip()
        normalized = " ".join(raw.split())
        if len(normalized) < 10 or sum(ch.isalnum() for ch in normalized) < 5:
            raise forms.ValidationError(
                "Enter announcement details of at least 10 characters."
            )
        if len(raw) > 4000:
            raise forms.ValidationError("Announcement details must be 4,000 characters or fewer.")
        return raw
