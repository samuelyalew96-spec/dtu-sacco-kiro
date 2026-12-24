from django import forms

from core.models import Member


class MemberRegistrationForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    password = forms.CharField(widget=forms.PasswordInput)
    employee_id = forms.CharField(max_length=30)
    full_name = forms.CharField(max_length=200)
    national_id = forms.CharField(max_length=50)
    gender = forms.ChoiceField(choices=Member.Gender.choices)
    marital_status = forms.ChoiceField(choices=Member.MaritalStatus.choices)
    phone_number = forms.CharField(max_length=20)
    department = forms.CharField(max_length=100)
    job_title = forms.CharField(max_length=100)
    gross_salary = forms.DecimalField(max_digits=15, decimal_places=2, min_value=0)
    date_joined_cooperative = forms.DateField(
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    is_permanent_employee = forms.BooleanField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_username(self):
        username = self.cleaned_data['username']
        from accounts.models import User
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('This username is already in use.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email']
        from accounts.models import User
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already registered.')
        return email

    def clean_employee_id(self):
        value = self.cleaned_data['employee_id']
        if Member.objects.filter(employee_id=value).exists():
            raise forms.ValidationError('This employee ID is already registered.')
        return value

    def clean_national_id(self):
        value = self.cleaned_data['national_id']
        if Member.objects.filter(national_id=value).exists():
            raise forms.ValidationError('This national ID is already registered.')
        return value
