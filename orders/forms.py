import re

from django import forms

from .models import Order

STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Delhi", "Jammu and Kashmir", "Ladakh",
    "Chandigarh", "Puducherry", "Andaman and Nicobar Islands", "Dadra and Nagar Haveli and Daman and Diu",
    "Lakshadweep",
]


def clean_phone(value):
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise forms.ValidationError("Enter a valid 10-digit mobile number.")
    return digits


def clean_pincode(value):
    value = (value or "").strip()
    if not re.fullmatch(r"[1-9]\d{5}", value):
        raise forms.ValidationError("Enter a valid 6-digit pincode.")
    return value


class CheckoutForm(forms.Form):
    full_name = forms.CharField(max_length=120)
    email = forms.EmailField()
    phone = forms.CharField(max_length=15)
    line1 = forms.CharField(max_length=200, label="Address line 1")
    line2 = forms.CharField(max_length=200, required=False, label="Address line 2 (optional)")
    city = forms.CharField(max_length=80, label="City / Town")
    state = forms.ChoiceField(choices=[("", "Select state")] + [(s, s) for s in STATES])
    pincode = forms.CharField(max_length=6, label="Pincode")
    notes = forms.CharField(required=False, widget=forms.Textarea, label="Order notes (optional)")
    payment_method = forms.ChoiceField(choices=[("upi", "UPI / Online Payment")], initial="upi")
    save_address = forms.BooleanField(required=False)
    is_gift = forms.BooleanField(required=False)
    gift_message = forms.CharField(required=False, max_length=250)
    gift_from = forms.CharField(required=False, max_length=80)

    PLACEHOLDERS = {
        "full_name": "Full name", "email": "you@example.com", "phone": "10-digit mobile number",
        "line1": "House no., building, street", "line2": "Area, landmark (optional)", "city": "City / town",
        "pincode": "6-digit pincode", "notes": "Notes about your order, e.g. gift message",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from . import razorpay_client
        if razorpay_client.enabled():
            self.fields["payment_method"].choices = [("razorpay", "Pay Online (UPI, Cards, Net Banking, Wallets)")]
            self.fields["payment_method"].initial = "razorpay"
        for name, f in self.fields.items():
            if name in ("payment_method", "save_address", "is_gift", "gift_message", "gift_from"):
                continue
            css = "form-control form-select" if isinstance(f, forms.ChoiceField) else "form-control"
            f.widget.attrs.update({"class": css, "placeholder": self.PLACEHOLDERS.get(name, "")})
            if name in self.errors if self.is_bound else False:
                f.widget.attrs["class"] += " is-invalid"
        self.fields["notes"].widget.attrs["rows"] = 3
        self.fields["phone"].widget.attrs["inputmode"] = "numeric"
        self.fields["pincode"].widget.attrs["inputmode"] = "numeric"

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])

    def clean_pincode(self):
        return clean_pincode(self.cleaned_data["pincode"])
