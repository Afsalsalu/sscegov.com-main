import re

from captcha.fields import CaptchaField, CaptchaTextInput
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import \
    PasswordChangeForm as DjangoPasswordChangeForm
from django.contrib.auth.forms import PasswordResetForm
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.forms import DateInput
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from .models import (Banner, CentreUserAccount, Department, Employee, HeadOffice,Table_Accountsmaster,Table_Companydetailsmaster,
                     KeralaSubCentre, State, StateService, AddState, DownloadForm, OnlineClass)

User = get_user_model()


class CustomPasswordChangeForm(DjangoPasswordChangeForm):
    """
    A form that lets a user change their password by entering their old
    password and a new password.
    """

    old_password = forms.CharField(
        label=_("Old password"),
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "autofocus": True}
        ),
    )
    new_password1 = forms.CharField(
        label=_("New password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=_("Enter a strong password that you have not used before."),
    )
    new_password2 = forms.CharField(
        label=_("New password confirmation"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Add customizations here if needed

    def clean(self):
        cleaned_data = super().clean()
        new_password1 = cleaned_data.get("new_password1")
        new_password2 = cleaned_data.get("new_password2")
        if new_password1 and new_password2 and new_password1 != new_password2:
            raise forms.ValidationError(
                _("The two password fields didn't match."),
                code="password_mismatch",
            )
        return cleaned_data


class LoginCaptchaTextInput(CaptchaTextInput):
    template_name = "web/widgets/login_captcha.html"


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=255,
        label=_("Username"),
        widget=forms.TextInput(
            attrs={
                "placeholder": _("Enter your username"),
                "autocomplete": "username",
                "class": "ssc-input",
            }
        ),
    )
    password = forms.CharField(
        label=_("Password"),
        widget=forms.PasswordInput(
            attrs={
                "placeholder": _("Enter your password"),
                "autocomplete": "current-password",
                "class": "ssc-input",
            }
        ),
    )

    captcha = CaptchaField(
        label=_("Enter the CAPTCHA"),
        widget=LoginCaptchaTextInput(
            attrs={
                "placeholder": _("Enter CAPTCHA"),
                "autocomplete": "off",
                "class": "ssc-input",
            }
        ),
    )


class CustomPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(label=_("Email"), max_length=254)


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name"]


class HeadOfficeForm(forms.ModelForm):
    class Meta:
        model = HeadOffice
        fields = ["name", "photo", "phone_number", "email"]


class EmployeeForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput)

    class Meta:
        model = Employee
        exclude = ["user"]  # Exclude the 'user' field
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
        }


class CentreUserForm(forms.ModelForm):
    is_active = forms.BooleanField(required=False, initial=True)

    class Meta:
        model = CentreUserAccount
        exclude = ["user", "username", "password", "usertype"]

        widgets = {
            "photo": forms.FileInput(attrs={"accept": "image/*"}),
            "aadhaar_front_side_uploading": forms.FileInput(
                attrs={"accept": "image/*"}
            ),
            "aadhaar_back_side_uploading": forms.FileInput(attrs={"accept": "image/*"}),
            "pan_card_uploading": forms.FileInput(attrs={"accept": "image/*"}),
            "sign_uploading": forms.FileInput(attrs={"accept": "image/*"}),
            "another_document": forms.FileInput(attrs={"accept": "image/*"}),
            # "latitude": forms.TextInput(attrs={"placeholder": "Enter latitude"}),
            # "longitude": forms.TextInput(attrs={"placeholder": "Enter longitude"}),
        }

    IMAGE_FIELDS = (
        "photo", "aadhaar_front_side_uploading", "aadhaar_back_side_uploading",
        "pan_card_uploading", "sign_uploading", "another_document",
    )
    IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "webp", "gif", "bmp")
    IMAGE_MAX_BYTES = 10 * 1024 * 1024
    PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")

    # field -> (required message, invalid-value message)
    FRIENDLY_MESSAGES = {
        "owner_centre": ("Owner centre is required.", None),
        "mobile": ("Mobile number is required.", "Enter a valid mobile number."),
        "alternative_mobile": (None, "Enter a valid mobile number."),
        "aadhaar_number": ("Aadhaar number is required.", "Enter a valid Aadhaar number."),
        "email": ("Email is required.", "Enter a valid email address."),
        "centre_email": (None, "Enter a valid email address."),
        "centre_phone_number": ("Centre phone number is required.", "Enter a valid phone number."),
        "state": ("State is required.", "Select a valid state."),
        "location": ("Location is required.", None),
        "pin_code": (None, "Enter a valid PIN code."),
    }

    def __init__(self, *args, **kwargs):
        kwargs.pop("request", None)
        super().__init__(*args, **kwargs)
        for name, (required_msg, invalid_msg) in self.FRIENDLY_MESSAGES.items():
            field = self.fields.get(name)
            if field is None:
                continue
            if required_msg:
                field.error_messages["required"] = required_msg
            if invalid_msg:
                field.error_messages["invalid"] = invalid_msg
        for name in self.IMAGE_FIELDS:
            self.fields[name].error_messages["invalid_image"] = "Please upload a valid image."
            self.fields[name].error_messages["invalid"] = "Please upload a valid image."

    def _changed(self, name):
        """True for a new record, or when the user edited this field (so legacy
        values on existing centres never block an unrelated edit)."""
        return not self.instance.pk or name in self.changed_data

    def _clean_image(self, name):
        image = self.cleaned_data.get(name)
        if image and hasattr(image, "content_type"):  # fresh upload only
            ext = image.name.rsplit(".", 1)[-1].lower() if "." in image.name else ""
            if ext not in self.IMAGE_EXTENSIONS:
                raise ValidationError("Upload a JPG, PNG or WEBP image.")
            if image.size > self.IMAGE_MAX_BYTES:
                raise ValidationError("Image must be 10 MB or smaller.")
        return image

    def clean_photo(self):
        return self._clean_image("photo")

    def clean_aadhaar_front_side_uploading(self):
        return self._clean_image("aadhaar_front_side_uploading")

    def clean_aadhaar_back_side_uploading(self):
        return self._clean_image("aadhaar_back_side_uploading")

    def clean_pan_card_uploading(self):
        return self._clean_image("pan_card_uploading")

    def clean_sign_uploading(self):
        return self._clean_image("sign_uploading")

    def clean_another_document(self):
        return self._clean_image("another_document")

    def clean_mobile(self):
        mobile = self.cleaned_data.get("mobile")
        if mobile is None:
            return mobile
        if len(str(mobile)) != 10:
            raise ValidationError("Enter a valid mobile number.")
        if self._changed("mobile") and CentreUserAccount.objects.filter(
            mobile=mobile
        ).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This mobile number is already in use.")
        return mobile

    def clean_alternative_mobile(self):
        alternative_mobile = self.cleaned_data.get("alternative_mobile")
        if alternative_mobile and len(str(alternative_mobile)) != 10:
            raise ValidationError("Enter a valid mobile number.")
        return alternative_mobile

    def clean_aadhaar_number(self):
        aadhaar_number = self.cleaned_data.get("aadhaar_number")
        if aadhaar_number is not None and len(str(aadhaar_number)) != 12:
            raise ValidationError("Enter a valid Aadhaar number.")
        return aadhaar_number

    def clean_pan_card_number(self):
        pan = (self.cleaned_data.get("pan_card_number") or "").strip().upper()
        if pan and self._changed("pan_card_number") and not self.PAN_RE.match(pan):
            raise ValidationError("Enter a valid PAN number.")
        return pan or None

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if not email:
            return email
        if not re.match(r"[^@]+@[^@]+\.[^@]+", email):
            raise ValidationError("Enter a valid email address.")
        if self._changed("email") and CentreUserAccount.objects.filter(
            email__iexact=email
        ).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This email address is already registered.")
        return email

    def clean_centre_phone_number(self):
        centre_phone_number = self.cleaned_data.get("centre_phone_number")
        if centre_phone_number is not None and len(str(centre_phone_number)) != 10:
            raise ValidationError("Enter a valid phone number.")
        return centre_phone_number

    def clean_state(self):
        state = self.cleaned_data.get("state") or ""
        if not re.match(r"^[a-zA-Z\s&]+$", state):  # '&' is in a valid choice key
            raise ValidationError("State must contain only letters and spaces.")
        return state

    def clean_district(self):
        # Model CharField(null=True) yields None for a blank value
        district = (self.cleaned_data.get("district") or "").strip()
        if not district:
            raise ValidationError("District is required.")
        if not re.match(r"^[a-zA-Z\s]+$", district):
            raise ValidationError("District must contain only letters and spaces.")
        return district

    def clean_taluk(self):
        taluk = self.cleaned_data.get("taluk")
        if taluk and not re.match(r"^[a-zA-Z\s]+$", taluk):
            raise ValidationError("Taluk must contain only letters and spaces.")
        return taluk

    def clean_pin_code(self):
        pin_code = self.cleaned_data.get("pin_code")
        if pin_code is not None and len(str(pin_code)) < 4:
            raise ValidationError("PIN code must be at least 4 digits long.")
        return pin_code

    # def clean_latitude(self):
    #     latitude = self.cleaned_data.get("latitude")
    #     if latitude:
    #         # Convert decimal latitude to string for regex or string-based operations
    #         latitude_str = str(latitude)
    #         # Example of validation using regex (for illustration purposes)
    #         latitude_pattern = re.compile(r"^[+-]?([1-8]?\d(\.\d+)?|90(\.0+)?)$")
    #         if not latitude_pattern.match(latitude_str):
    #             raise forms.ValidationError("Invalid latitude format.")
    #     return latitude

    # def clean_longitude(self):
    #     longitude = self.cleaned_data.get("longitude")
    #     if longitude:
    #         # Convert decimal longitude to string for regex or string-based operations
    #         longitude_str = str(longitude)
    #         # Example of validation using regex (for illustration purposes)
    #         longitude_pattern = re.compile(
    #             r"^[+-]?((1[0-7]\d(\.\d+)?|180(\.0+)?)|(\d{1,2}(\.\d+)?))$"
    #         )
    #         if not longitude_pattern.match(longitude_str):
    #             raise forms.ValidationError("Invalid longitude format.")
    #     else:
    #         raise forms.ValidationError("no longitude")
    #     return longitude

class ServiceFilterForm(forms.Form):
    show_popular = forms.BooleanField(required=False, label="Show Popular Services")


class KeralaSubCentreForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput)
    username = forms.CharField(max_length=255)

    class Meta:
        model = KeralaSubCentre
        exclude = ["user"]

        widgets = {
            "photo": forms.FileInput(
                attrs={"accept": "image/*"}
            ),  # Add this to accept only image files
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["photo"].required = False


class StateForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput)
    username = forms.CharField(max_length=255)

    class Meta:
        model = State
        exclude = ["user"]

        widgets = {
            "photo": forms.FileInput(attrs={"accept": "image/*"}),
            "aadhaar_uploading": forms.FileInput(attrs={"accept": "image/*"}),
            "pan_card_uploading": forms.FileInput(attrs={"accept": "image/*"}),
            "sign_uploading": forms.FileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)
        self.fields["photo"].required = False
        self.fields["aadhaar_uploading"].required = True
        self.fields["pan_card_uploading"].required = True
        self.fields["sign_uploading"].required = True

    def clean_mobile(self):
        mobile = self.cleaned_data.get("mobile")
        if len(str(mobile)) != 10:
            raise ValidationError("Mobile number must be 10 digits long.")
        return mobile

    def clean_aadhaar_number(self):
        aadhaar_number = self.cleaned_data.get("aadhaar_number")
        if len(str(aadhaar_number)) != 12:
            raise ValidationError("Aadhaar number must be 12 digits long.")
        return aadhaar_number

    def clean_pan_card_number(self):
        pan_card_number = self.cleaned_data.get("pan_card_number")
        if len(pan_card_number) != 10:
            raise ValidationError("PAN card number must be 10 characters long.")
        return pan_card_number

    def clean_username(self):
        username = self.cleaned_data.get("username")
        if User.objects.filter(username=username).exists():
            raise ValidationError("Username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data.get("email")
        if not re.match(r"[^@]+@[^@]+\.[^@]+", email):
            raise ValidationError("Enter a valid email address.")
        return email

    def clean_state(self):
        state = self.cleaned_data.get("state")
        if not re.match(r"^[a-zA-Z\s]+$", state):
            raise ValidationError("State must contain only letters and spaces.")
        return state

    def clean_District(self):
        District = self.cleaned_data.get("District")
        if not re.match(r"^[a-zA-Z\s]+$", District):
            raise ValidationError("District must contain only letters and spaces.")
        return District

    def clean_taluk(self):
        taluk = self.cleaned_data.get("taluk")
        if not re.match(r"^[a-zA-Z\s]+$", taluk):
            raise ValidationError("Taluk must contain only letters and spaces.")
        return taluk

    def clean_pin_code(self):
        pin_code = self.cleaned_data.get("pin_code")
        if len(str(pin_code)) < 4:
            raise ValidationError("PIN code must be at least 4 digits long.")
        return pin_code




# //////////////////////////////////////////// ACCOUNTS FORMS START //////////////////////////////////////////// #


# ACCOUNT MASTER


# ACCOUNT MASTER

from django import forms
from django.utils.html import mark_safe
from .models import Table_Accountsmaster

class AccountMasterForm(forms.ModelForm):
    class Meta:
        model = Table_Accountsmaster
        fields = [
            'head', 'group', 'gstno', 'category', 'address1', 'state', 'address2',
            'statecode', 'address3', 'panno', 'district', 'creditlimit', 'email',
            'creditdays', 'telno', 'pricegroup', 'mobile', 'opbalance', 'whattsapp',
            'debitcredit', 'currentbalance',
        ]
        widgets = {
            'head': forms.TextInput(attrs={
                'class': 'custom-class',
                'style': 'background-color:rgb(185, 233, 246);text-transform: uppercase;',
            }),
            'gstno': forms.TextInput(attrs={
                'style': 'text-transform: uppercase;',
            }),
            'state': forms.TextInput(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'statecode': forms.TextInput(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'panno': forms.TextInput(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'creditlimit': forms.NumberInput(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'creditdays': forms.NumberInput(attrs={
                'style': 'width: 350px;',   # Adjust the width as needed
            }),
            'opbalance': forms.NumberInput(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'currentbalance': forms.NumberInput(attrs={
                'style': 'width: 150px; height: 40px; background-color: rgb(185, 233, 246);',  # Increased height and color red
                'readonly': 'readonly',  # Make the field read-only
            }),
            'group': forms.Select(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'category': forms.Select(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'pricegroup': forms.Select(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
            'debitcredit': forms.Select(attrs={
                'style': 'width: 350px;',  # Adjust the width as needed
            }),
        }
        labels = {
            'head': 'Head',
            'group': 'Account Group',
            'gstno': 'GST Number',
            'category': 'Category',
            'address1': 'Address 1',
            'state': 'State',
            'address2': 'Address 2',
            'statecode': 'State Code',
            'address3': 'Address 3',
            'panno': 'PAN Number',
            'district': 'District',
            'creditlimit': 'Credit Limit',
            'email': 'Email Address',
            'creditdays': 'Credit Days',
            'telno': 'Telephone Number',
            'pricegroup': 'Price Group',
            'mobile': 'Mobile Number',
            'opbalance': 'Opening Balance',
            'whattsapp': 'WhatsApp Number',
            'debitcredit': 'Debit/Credit',
            'currentbalance': 'Current Balance',
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super(AccountMasterForm, self).__init__(*args, **kwargs)
        instance = kwargs.get('instance')
        if instance:
            self.fields['head'].widget.attrs['readonly'] = False
            self.fields['head'].required = False

    def clean_head(self):
        head = self.cleaned_data.get('head')
        if self.user is None:
            raise forms.ValidationError("User must be provided for validation.")

        # Check if the head already exists for this user
        if Table_Accountsmaster.objects.filter(head=head, user=self.user).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This head already exists for your account. Please choose a different one.")
        
        return head

    def clean_mobile(self):
        mobile = self.cleaned_data.get('mobile')
        if mobile and len(mobile) != 10:
            raise forms.ValidationError(mark_safe("<span style='color:red; font-size:12px;'>Mobile number must be 10 digits long.</span>"))
        return mobile

    def clean_whattsapp(self):
        whattsapp = self.cleaned_data.get('whattsapp')
        if whattsapp and len(whattsapp) != 10:
            raise forms.ValidationError(mark_safe("<span style='color:red; font-size:12px;'>WhatsApp number must be 10 digits long.</span>"))
        return whattsapp




class ComapnyDetailsMasterForm(forms.ModelForm):
    class Meta:
        model = Table_Companydetailsmaster
        fields = [
            "company_id",
            "companyname",
            "address1",
            "pinCode",
            "address2",
            "phoneno",
            "address3",
            "mobile",
            "email",
            "gst",
            "pan",
            "finyearfrom",
            "finyearto",
        ]

        labels = {
            "company_id": "Company ID",
            "companyname": "Company Name",
            "address1": "Address 1",
            "address2": "Address 2",
            "address3": "Address 3",
            "pinCode": "Pin Code",
            "phoneno": "Phone Number",
            "mobile": "Mobile Number",
            "email": "Email Address",
            "gst": "GST Number",
            "pan": "PAN Number",
            "finyearfrom": "Financial Year From",
            "finyearto": "Financial Year To",
        }

        widgets = {
            "companyname": forms.TextInput(
                attrs={
                    "class": "custom-class",
                    "style": "background-color:rgb(185, 233, 246); text-transform: uppercase;",
                }
            ),
            "company_id": forms.TextInput(
                attrs={
                    "style": "text-transform: uppercase; width:90px; padding-left:35px"
                }
            ),
            "gst": forms.TextInput(attrs={"style": "text-transform: uppercase;"}),
            "pan": forms.TextInput(attrs={"style": "text-transform: uppercase;"}),
            "finyearfrom": DateInput(
                format="%d/%m/%Y", attrs={"type": "date", "style": "width: 130px;"}
            ),
            "finyearto": DateInput(
                format="%d/%m/%Y",
                attrs={"type": "date", "style": "width: 130px; margin-left: 18px;"},
            ),
        }

    def _init_(self, *args, **kwargs):
        self.instance = kwargs.get("instance", None)
        super(ComapnyDetailsMasterForm, self)._init_(*args, **kwargs)

        if self.instance and self.instance.pk:
            # If editing an existing instance, exclude finyearfrom and finyearto fields
            self.fields.pop("finyearfrom")
            self.fields.pop("finyearto")

        if self.instance and self.instance.pk:
            self.fields["company_id"].widget.attrs["readonly"] = True
            self.fields["company_id"].widget.attrs[
                "style"
            ] += " background-color: lightgrey; text-align: center;"

    def clean_companyname(self):
        companyname = self.cleaned_data.get("companyname")
        if companyname:
            companyname = companyname.upper()
            # Check for uniqueness of companyname excluding the current instance if it's an update
            qs = Table_Companydetailsmaster.objects.filter(companyname=companyname)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("This COMPANY NAME already exists.")
        return companyname

    def clean_company_id(self):
        company_id = self.cleaned_data.get("company_id")
        if company_id and not company_id.isalpha():
            raise forms.ValidationError("Company ID must contain only letters.")
        return company_id.upper() if company_id else None

    def clean_gst(self):
        gst = self.cleaned_data.get("gst")
        if gst and len(gst) != 15:
            raise forms.ValidationError(
                "GST number must be exactly 15 characters long."
            )
        # Check for uniqueness of GST number excluding the current instance if it's an update
        qs = Table_Companydetailsmaster.objects.filter(gst=gst)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("This GST number already exists.")
        return gst.upper() if gst else None

    def clean_pan(self):
        pan = self.cleaned_data.get("pan")
        if pan and len(pan) != 10:
            raise forms.ValidationError(
                "PAN number must be exactly 10 characters long."
            )
        return pan.upper() if pan else None

    def clean_mobile(self):
        mobile = self.cleaned_data.get("mobile")
        if mobile and (not mobile.isdigit() or len(mobile) != 10):
            raise forms.ValidationError("Mobile number must contain 10 digits only.")
        return mobile

    def clean(self):
        cleaned_data = super().clean()
        company_id = cleaned_data.get("company_id")
        if company_id:
            # Check for uniqueness of company_id excluding the current instance if it's an update
            qs = Table_Companydetailsmaster.objects.filter(company_id=company_id)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error(
                    "company_id", f"Company ID '{company_id}' already exists."
                )
        return cleaned_data

    def save(self, commit=True):
        try:
            return super(ComapnyDetailsMasterForm, self).save(commit=commit)
        except IntegrityError:
            self.add_error(
                "company_id",
                f"Company ID '{self.cleaned_data.get('company_id')}' already exists.",
            )
            raise ValidationError(
                f"Company ID '{self.cleaned_data.get('company_id')}' already exists."
            )



# //////////////////////////////////////////// ACCOUNTS FORMS END //////////////////////////////////////////// #



 

    


class BannerForm(forms.ModelForm):
    class Meta:
        model = Banner
        fields = ["image", "title", "display_order", "is_active"]
        widgets = {"image": forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp"})}


COVER_ALLOWED_EXTENSIONS = ("jpg", "jpeg", "png", "webp")
COVER_MAX_BYTES = 5 * 1024 * 1024
STEP_MAX_LENGTH = 500


class StateServiceForm(forms.ModelForm):
    remove_cover_image = forms.BooleanField(required=False)

    class Meta:
        model = StateService
        fields = ["service_name", "service_logo", "service_link", "is_active",
                  "is_popular", "cover_image", "description"]
        widgets = {
            "cover_image": forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp"}),
            "description": forms.Textarea(attrs={"rows": 6, "maxlength": 5000}),
        }

    def clean_cover_image(self):
        image = self.cleaned_data.get("cover_image")
        # Only validate fresh uploads (existing files have no content_type)
        if image and hasattr(image, "content_type"):
            ext = image.name.rsplit(".", 1)[-1].lower() if "." in image.name else ""
            if ext not in COVER_ALLOWED_EXTENSIONS:
                raise ValidationError("Cover image must be JPG, JPEG, PNG or WEBP.")
            if image.size > COVER_MAX_BYTES:
                raise ValidationError("Cover image must be 5 MB or smaller.")
        return image

    def clean_description(self):
        text = (self.cleaned_data.get("description") or "").strip()
        if len(text) > 5000:
            raise ValidationError("Description must be 5000 characters or fewer.")
        return text


PDF_MAX_BYTES = 20 * 1024 * 1024


class ServiceChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.service_name} ({obj.state.state_name})"


class DownloadFormForm(forms.ModelForm):
    AVAILABILITY = [("all", "All"), ("selected", "Selected")]
    state_scope = forms.ChoiceField(
        choices=[("all", "All States"), ("selected", "Selected States")],
        widget=forms.RadioSelect, initial="all",
    )
    service_scope = forms.ChoiceField(
        choices=[("all", "All Services"), ("selected", "Selected Services")],
        widget=forms.RadioSelect, initial="all",
    )
    states = forms.ModelMultipleChoiceField(
        queryset=AddState.objects.none(), required=False, widget=forms.CheckboxSelectMultiple,
    )
    services = ServiceChoiceField(
        queryset=StateService.objects.none(), required=False, widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = DownloadForm
        fields = ["title", "pdf"]
        widgets = {"pdf": forms.FileInput(attrs={"accept": "application/pdf,.pdf"})}
        error_messages = {"title": {"required": "Form title is required."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["states"].queryset = AddState.objects.order_by("state_name")
        self.fields["services"].queryset = (
            StateService.objects.select_related("state").order_by("service_name", "state__state_name")
        )
        self.fields["title"].required = True
        self.fields["pdf"].error_messages["required"] = "Please upload a PDF file."
        if self.instance.pk and not self.is_bound:
            self.initial["state_scope"] = "all" if self.instance.all_states else "selected"
            self.initial["service_scope"] = "all" if self.instance.all_services else "selected"
            self.initial["states"] = list(self.instance.states.values_list("pk", flat=True))
            self.initial["services"] = list(self.instance.services.values_list("pk", flat=True))

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise ValidationError("Form title is required.")
        return title

    def clean_pdf(self):
        pdf = self.cleaned_data.get("pdf")
        if pdf and hasattr(pdf, "content_type"):  # only fresh uploads
            if not pdf.name.lower().endswith(".pdf"):
                raise ValidationError("Upload a PDF file (.pdf).")
            if pdf.size > PDF_MAX_BYTES:
                raise ValidationError("PDF must be 20 MB or smaller.")
            head = pdf.read(5)
            pdf.seek(0)
            if head != b"%PDF-":
                raise ValidationError("This file is not a valid PDF.")
        return pdf

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("state_scope") == "selected" and not cleaned.get("states"):
            self.add_error("states", "Select at least one state.")
        if cleaned.get("service_scope") == "selected" and not cleaned.get("services"):
            self.add_error("services", "Select at least one service.")
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.all_states = self.cleaned_data["state_scope"] == "all"
        obj.all_services = self.cleaned_data["service_scope"] == "all"
        if commit:
            obj.save()
            self.save_availability()
        return obj

    def save_availability(self):
        # "All" scopes store no explicit rows, so there are no stale mappings
        obj = self.instance
        obj.states.set([] if obj.all_states else self.cleaned_data["states"])
        obj.services.set([] if obj.all_services else self.cleaned_data["services"])


class OnlineClassForm(forms.ModelForm):
    video_type = forms.ChoiceField(
        choices=OnlineClass.VIDEO_TYPE_CHOICES, widget=forms.RadioSelect,
        error_messages={"required": "Select a video type."},
    )
    youtube_url = forms.CharField(required=False, max_length=300)

    class Meta:
        model = OnlineClass
        fields = ["title", "description", "thumbnail", "video_file"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3, "maxlength": 255}),
            "thumbnail": forms.FileInput(attrs={"accept": "image/*"}),
            "video_file": forms.FileInput(attrs={"accept": "video/mp4,video/webm,.mp4,.webm,.ogv"}),
        }
        error_messages = {"title": {"required": "Class title is required."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = True
        self.fields["video_file"].required = False
        if self.instance.pk and not self.is_bound:
            self.initial["video_type"] = self.instance.video_type or None
            if self.instance.youtube_video_id:
                self.initial["youtube_url"] = f"https://www.youtube.com/watch?v={self.instance.youtube_video_id}"

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise ValidationError("Class title is required.")
        return title

    def clean_thumbnail(self):
        image = self.cleaned_data.get("thumbnail")
        if image and hasattr(image, "content_type"):
            ext = image.name.rsplit(".", 1)[-1].lower() if "." in image.name else ""
            if ext not in ("jpg", "jpeg", "png", "webp", "gif"):
                raise ValidationError("Upload a JPG, PNG or WEBP image.")
            if image.size > 5 * 1024 * 1024:
                raise ValidationError("Thumbnail must be 5 MB or smaller.")
        return image

    def clean_video_file(self):
        video = self.cleaned_data.get("video_file")
        if video and hasattr(video, "content_type"):  # fresh upload only
            from .online_class_media import validate_video_upload
            validate_video_upload(video)
        return video

    def clean(self):
        cleaned = super().clean()
        vtype = cleaned.get("video_type")
        if vtype == OnlineClass.VIDEO_YOUTUBE:
            from .online_class_media import parse_youtube_id
            url = (cleaned.get("youtube_url") or "").strip()
            if not url:
                self.add_error("youtube_url", "Enter the YouTube video URL.")
            else:
                video_id = parse_youtube_id(url)
                if not video_id:
                    self.add_error("youtube_url", "Enter a valid YouTube video URL (youtube.com or youtu.be).")
                cleaned["youtube_video_id"] = video_id or ""
            self.errors.pop("video_file", None)  # inactive field is ignored
            cleaned["video_file"] = None
        elif vtype == OnlineClass.VIDEO_UPLOAD:
            has_new = bool(self.files.get("video_file"))
            had_upload = self.instance.pk and self.instance.video_type == OnlineClass.VIDEO_UPLOAD and self.instance.video_file
            if "video_file" not in self.errors and not has_new and not had_upload:
                self.add_error("video_file", "Upload a video file (MP4 or WebM, up to 50 MB).")
        return cleaned


# ---------------------------------------------------------------------------
# Enquiry & Customer Support
# ---------------------------------------------------------------------------
class _VerbatimText(forms.CharField):
    """Text kept exactly as typed (no trimming); blank-only input is rejected."""

    def __init__(self, **kwargs):
        kwargs.setdefault("strip", False)
        super().__init__(**kwargs)

    def clean(self, value):
        value = super().clean(value)
        if value is not None and not str(value).strip():
            raise forms.ValidationError("This field is required.", code="required")
        return value


class EnquiryTicketForm(forms.Form):
    subject = _VerbatimText(max_length=200, label="Subject")
    category = forms.ChoiceField(choices=[], label="Category")
    message = _VerbatimText(max_length=5000, widget=forms.Textarea(attrs={"rows": 7}), label="Message")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import EnquiryTicket
        self.fields["category"].choices = EnquiryTicket.CATEGORY_CHOICES

    def clean_subject(self):
        return " ".join(self.cleaned_data["subject"].split())


class EnquiryReplyForm(forms.Form):
    body = _VerbatimText(max_length=5000, widget=forms.Textarea(attrs={"rows": 4}), label="Reply")


class EnquiryStatusForm(forms.Form):
    status = forms.ChoiceField(choices=[])
    note = forms.CharField(max_length=200, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import EnquiryTicket
        self.fields["status"].choices = EnquiryTicket.STATUS_CHOICES


class EnquirySettingsForm(forms.Form):
    admin_notification_email = forms.EmailField(required=False, label="Admin notification email")


class WhatsAppContactForm(forms.Form):
    label = forms.CharField(max_length=120, label="Contact Label")
    whatsapp_number = forms.CharField(max_length=30, label="WhatsApp Number")
    is_active = forms.BooleanField(required=False, initial=True, label="Active")
    states = forms.ModelMultipleChoiceField(
        queryset=None, required=False, widget=forms.CheckboxSelectMultiple, label="States"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import AddState
        self.fields["states"].queryset = AddState.objects.order_by("state_name")

    def clean_label(self):
        value = self.cleaned_data["label"].strip()
        if not value:
            raise forms.ValidationError("This field is required.")
        return value

    def clean_whatsapp_number(self):
        from .whatsapp_service import normalize_number
        return normalize_number(self.cleaned_data["whatsapp_number"])
