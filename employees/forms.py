"""
Forms for the employees app.

EmployeeCreateForm creates BOTH a User account AND an Employee profile
in a single form submission — because in our model, every Employee MUST
have an attached User (OneToOneField, non-nullable).

EmployeeEditForm updates an existing User + Employee pair.

DepartmentCreateForm creates a new Department.
PositionCreateForm creates a new Position within a department.
"""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from accounts.models import Role
from .models import Department, Position, Employee

User = get_user_model()


class EmployeeCreateForm(forms.Form):
    """
    Single combined form for creating a new User + Employee in one step.
    Using forms.Form (not ModelForm) because we need to handle two models
    and want full control over the field ordering / grouping.
    """

    # ---- Account section (creates the User) --------------------------------
    email = forms.EmailField(
        label=_('Email'),
        widget=forms.EmailInput(attrs={'placeholder': 'firstname.lastname@pdp.uz'}),
    )
    first_name = forms.CharField(
        label=_('First name'),
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': _('First name')}),
    )
    last_name = forms.CharField(
        label=_('Last name'),
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': _('Last name')}),
    )
    phone = forms.CharField(
        label=_('Phone'),
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '+998 90 123 45 67'}),
    )
    role = forms.ChoiceField(
        label=_('Role'),
        choices=Role.choices,
        initial=Role.EMPLOYEE,
    )
    password = forms.CharField(
        label=_('Password'),
        widget=forms.PasswordInput(attrs={'placeholder': _('Minimum 8 characters')}),
        help_text=_('Initial password. The employee can change it later.'),
    )

    # ---- Employment section (creates the Employee) -------------------------
    employee_id = forms.CharField(
        label=_('Employee ID'),
        max_length=20,
        help_text=_('Auto-suggested; you can change it.'),
    )
    department = forms.ModelChoiceField(
        label=_('Department'),
        queryset=Department.objects.filter(is_active=True).order_by('name'),
    )
    position = forms.ModelChoiceField(
        label=_('Position'),
        queryset=Position.objects.filter(is_active=True).select_related('department').order_by('department__name', 'title'),
    )
    manager = forms.ModelChoiceField(
        label=_('Manager'),
        queryset=Employee.objects.select_related('user').order_by('user__first_name'),
        required=False,
        empty_label=_('— No manager —'),
    )
    status = forms.ChoiceField(
        label=_('Status'),
        choices=Employee.Status.choices,
        initial=Employee.Status.ACTIVE,
    )
    hire_date = forms.DateField(
        label=_('Hire date'),
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    # ---- Personal section --------------------------------------------------
    pinfl = forms.CharField(
        label=_('PINFL (JSHSHIR)'),
        max_length=14,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': _('14 digits')}),
    )
    passport_series = forms.CharField(
        label=_('Passport series'),
        max_length=2,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'AA'}),
    )
    passport_number = forms.CharField(
        label=_('Passport number'),
        max_length=10,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '1234567'}),
    )
    stir = forms.CharField(
        label=_('Tax ID (STIR)'),
        max_length=20,
        required=False,
    )
    date_of_birth = forms.DateField(
        label=_('Date of birth'),
        required=False,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    gender = forms.ChoiceField(
        label=_('Gender'),
        choices=[('', _('—'))] + list(Employee.Gender.choices),
        required=False,
    )

    # ---- Address section ---------------------------------------------------
    viloyat = forms.CharField(
        label=_('Region (viloyat)'),
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': _('e.g. Toshkent shahri')}),
    )
    tuman = forms.CharField(
        label=_('District (tuman)'),
        max_length=100,
        required=False,
    )
    address = forms.CharField(
        label=_('Street address'),
        required=False,
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': _('Street, house, apartment')}),
    )

    # ---- Emergency contact section -----------------------------------------
    emergency_name = forms.CharField(
        label=_('Emergency contact name'),
        max_length=200,
        required=False,
    )
    emergency_phone = forms.CharField(
        label=_('Emergency contact phone'),
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '+998 90 123 45 67'}),
    )

    # =======================================================================
    # Validation
    # =======================================================================

    def clean_email(self):
        email = self.cleaned_data['email'].lower().strip()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(_('A user with this email already exists.'))
        return email

    def clean_employee_id(self):
        eid = self.cleaned_data['employee_id'].strip().upper()
        if Employee.objects.filter(employee_id=eid).exists():
            raise ValidationError(_('This Employee ID is already taken.'))
        return eid

    def clean_pinfl(self):
        pinfl = self.cleaned_data.get('pinfl', '').strip()
        if pinfl:
            if not pinfl.isdigit() or len(pinfl) != 14:
                raise ValidationError(_('PINFL must be exactly 14 digits.'))
            if Employee.objects.filter(pinfl=pinfl).exists():
                raise ValidationError(_('This PINFL is already registered.'))
        return pinfl or None  # store as NULL if empty

    def clean_password(self):
        password = self.cleaned_data['password']
        validate_password(password)
        return password

    def clean(self):
        """Cross-field validation: position must belong to the chosen department."""
        cleaned = super().clean()
        dept = cleaned.get('department')
        pos = cleaned.get('position')
        if dept and pos and pos.department_id != dept.id:
            self.add_error(
                'position',
                _('This position does not belong to the selected department.'),
            )
        return cleaned

    # =======================================================================
    # Save
    # =======================================================================

    def save(self):
        """Create the User and Employee atomically."""
        from django.db import transaction
        data = self.cleaned_data

        with transaction.atomic():
            user = User.objects.create_user(
                email=data['email'],
                password=data['password'],
                first_name=data['first_name'],
                last_name=data['last_name'],
                phone=data.get('phone', ''),
                role=data['role'],
            )
            employee = Employee.objects.create(
                user=user,
                employee_id=data['employee_id'],
                pinfl=data.get('pinfl'),
                passport_series=data.get('passport_series', ''),
                passport_number=data.get('passport_number', ''),
                stir=data.get('stir', ''),
                date_of_birth=data.get('date_of_birth'),
                gender=data.get('gender', ''),
                viloyat=data.get('viloyat', ''),
                tuman=data.get('tuman', ''),
                address=data.get('address', ''),
                department=data['department'],
                position=data['position'],
                manager=data.get('manager'),
                status=data['status'],
                hire_date=data['hire_date'],
                emergency_name=data.get('emergency_name', ''),
                emergency_phone=data.get('emergency_phone', ''),
            )
        return employee


# ===========================================================================
# Employee EDIT form
# ===========================================================================

class EmployeeEditForm(forms.Form):
    """
    Edit an existing Employee + associated User.
    Mirrors EmployeeCreateForm but:
    - No password field (we don't reset passwords from here)
    - Email/employee_id/PINFL validators exclude the current record from
      duplicate checks (so 'keep the same value' is allowed)
    - Initial values populated from the existing employee in __init__
    - Manager dropdown excludes the employee themselves
    """

    # ---- Account section ---------------------------------------------------
    email = forms.EmailField(
        label=_('Email'),
        widget=forms.EmailInput(attrs={'placeholder': 'firstname.lastname@pdp.uz'}),
    )
    first_name = forms.CharField(
        label=_('First name'),
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': _('First name')}),
    )
    last_name = forms.CharField(
        label=_('Last name'),
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': _('Last name')}),
    )
    phone = forms.CharField(
        label=_('Phone'),
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '+998 90 123 45 67'}),
    )
    role = forms.ChoiceField(
        label=_('Role'),
        choices=Role.choices,
    )

    # ---- Employment section ------------------------------------------------
    employee_id = forms.CharField(
        label=_('Employee ID'),
        max_length=20,
    )
    department = forms.ModelChoiceField(
        label=_('Department'),
        queryset=Department.objects.filter(is_active=True).order_by('name'),
    )
    position = forms.ModelChoiceField(
        label=_('Position'),
        queryset=Position.objects.filter(is_active=True).select_related('department').order_by('department__name', 'title'),
    )
    manager = forms.ModelChoiceField(
        label=_('Manager'),
        queryset=Employee.objects.select_related('user').order_by('user__first_name'),
        required=False,
        empty_label=_('— No manager —'),
    )
    status = forms.ChoiceField(
        label=_('Status'),
        choices=Employee.Status.choices,
    )
    hire_date = forms.DateField(
        label=_('Hire date'),
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    # ---- Personal section --------------------------------------------------
    pinfl = forms.CharField(
        label=_('PINFL (JSHSHIR)'),
        max_length=14,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': _('14 digits')}),
    )
    passport_series = forms.CharField(
        label=_('Passport series'),
        max_length=2,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'AA'}),
    )
    passport_number = forms.CharField(
        label=_('Passport number'),
        max_length=10,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '1234567'}),
    )
    stir = forms.CharField(
        label=_('Tax ID (STIR)'),
        max_length=20,
        required=False,
    )
    date_of_birth = forms.DateField(
        label=_('Date of birth'),
        required=False,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    gender = forms.ChoiceField(
        label=_('Gender'),
        choices=[('', _('—'))] + list(Employee.Gender.choices),
        required=False,
    )

    # ---- Address section ---------------------------------------------------
    viloyat = forms.CharField(
        label=_('Region (viloyat)'),
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': _('e.g. Toshkent shahri')}),
    )
    tuman = forms.CharField(
        label=_('District (tuman)'),
        max_length=100,
        required=False,
    )
    address = forms.CharField(
        label=_('Street address'),
        required=False,
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': _('Street, house, apartment')}),
    )

    # ---- Emergency contact section -----------------------------------------
    emergency_name = forms.CharField(
        label=_('Emergency contact name'),
        max_length=200,
        required=False,
    )
    emergency_phone = forms.CharField(
        label=_('Emergency contact phone'),
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '+998 90 123 45 67'}),
    )

    # =======================================================================
    # Init: stash the employee and exclude self from manager choices
    # =======================================================================

    def __init__(self, *args, employee=None, **kwargs):
        self.employee = employee
        super().__init__(*args, **kwargs)

        if employee is not None:
            # An employee can't be their own manager
            self.fields['manager'].queryset = (
                Employee.objects
                .exclude(pk=employee.pk)
                .select_related('user')
                .order_by('user__first_name')
            )

    # =======================================================================
    # Validation (duplicate checks exclude the current record)
    # =======================================================================

    def clean_email(self):
        email = self.cleaned_data['email'].lower().strip()
        qs = User.objects.filter(email__iexact=email)
        if self.employee:
            qs = qs.exclude(pk=self.employee.user_id)
        if qs.exists():
            raise ValidationError(_('Another user with this email already exists.'))
        return email

    def clean_employee_id(self):
        eid = self.cleaned_data['employee_id'].strip().upper()
        qs = Employee.objects.filter(employee_id=eid)
        if self.employee:
            qs = qs.exclude(pk=self.employee.pk)
        if qs.exists():
            raise ValidationError(_('This Employee ID is already taken.'))
        return eid

    def clean_pinfl(self):
        pinfl = self.cleaned_data.get('pinfl', '').strip()
        if pinfl:
            if not pinfl.isdigit() or len(pinfl) != 14:
                raise ValidationError(_('PINFL must be exactly 14 digits.'))
            qs = Employee.objects.filter(pinfl=pinfl)
            if self.employee:
                qs = qs.exclude(pk=self.employee.pk)
            if qs.exists():
                raise ValidationError(_('This PINFL is already registered.'))
        return pinfl or None

    def clean(self):
        """Cross-field validation: position must belong to the chosen department."""
        cleaned = super().clean()
        dept = cleaned.get('department')
        pos = cleaned.get('position')
        if dept and pos and pos.department_id != dept.id:
            self.add_error(
                'position',
                _('This position does not belong to the selected department.'),
            )
        return cleaned

    # =======================================================================
    # Save
    # =======================================================================

    def save(self):
        """Update the User and Employee atomically."""
        from django.db import transaction
        data = self.cleaned_data
        employee = self.employee

        with transaction.atomic():
            # ---- Update the User ----
            user = employee.user
            user.email = data['email']
            user.first_name = data['first_name']
            user.last_name = data['last_name']
            user.phone = data.get('phone', '')
            user.role = data['role']
            user.save()

            # ---- Update the Employee ----
            employee.employee_id = data['employee_id']
            employee.pinfl = data.get('pinfl')
            employee.passport_series = data.get('passport_series', '')
            employee.passport_number = data.get('passport_number', '')
            employee.stir = data.get('stir', '')
            employee.date_of_birth = data.get('date_of_birth')
            employee.gender = data.get('gender', '')
            employee.viloyat = data.get('viloyat', '')
            employee.tuman = data.get('tuman', '')
            employee.address = data.get('address', '')
            employee.department = data['department']
            employee.position = data['position']
            employee.manager = data.get('manager')
            employee.status = data['status']
            employee.hire_date = data['hire_date']
            employee.emergency_name = data.get('emergency_name', '')
            employee.emergency_phone = data.get('emergency_phone', '')
            employee.save()
        return employee


# ===========================================================================
# Department form
# ===========================================================================

class DepartmentCreateForm(forms.Form):
    """Form for creating a new Department."""

    name = forms.CharField(
        label=_('Name'),
        max_length=100,
        widget=forms.TextInput(attrs={'placeholder': _('e.g. Information Technology')}),
    )
    code = forms.CharField(
        label=_('Code'),
        max_length=10,
        help_text=_('Short uppercase code, e.g. IT, HR, FIN.'),
        widget=forms.TextInput(attrs={'placeholder': 'IT', 'style': 'text-transform:uppercase;'}),
    )
    description = forms.CharField(
        label=_('Description'),
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'placeholder': _('What does this department do?'),
        }),
    )
    parent = forms.ModelChoiceField(
        label=_('Parent department'),
        queryset=Department.objects.filter(is_active=True).order_by('name'),
        required=False,
        empty_label=_('— None (top-level) —'),
        help_text=_('Optional. Used for org hierarchy.'),
    )
    head = forms.ModelChoiceField(
        label=_('Department head'),
        queryset=None,  # set in __init__ — needs the User model
        required=False,
        empty_label=_('— Not assigned —'),
        help_text=_('You can assign a head later.'),
    )
    is_active = forms.BooleanField(
        label=_('Active'),
        required=False,
        initial=True,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Heads can be anyone with HR_ADMIN or MANAGER role
        self.fields['head'].queryset = (
            User.objects
            .filter(role__in=[Role.HR_ADMIN, Role.MANAGER])
            .order_by('first_name', 'last_name')
        )

    # ---- Validation --------------------------------------------------------

    def clean_code(self):
        code = self.cleaned_data['code'].strip().upper()
        if not code:
            raise ValidationError(_('Code is required.'))
        if not code.replace('_', '').isalnum():
            raise ValidationError(_('Code can only contain letters, digits, and underscores.'))
        if Department.objects.filter(code__iexact=code).exists():
            raise ValidationError(_('A department with this code already exists.'))
        return code

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if Department.objects.filter(name__iexact=name).exists():
            raise ValidationError(_('A department with this name already exists.'))
        return name

    def save(self):
        data = self.cleaned_data
        return Department.objects.create(
            name=data['name'],
            code=data['code'],
            description=data.get('description', ''),
            parent=data.get('parent'),
            head=data.get('head'),
            is_active=data.get('is_active', True),
        )


# ===========================================================================
# Position form
# ===========================================================================

class PositionCreateForm(forms.Form):
    """Form for creating a new Position."""

    title = forms.CharField(
        label=_('Title'),
        max_length=100,
        widget=forms.TextInput(attrs={'placeholder': _('e.g. Senior Software Engineer')}),
    )
    department = forms.ModelChoiceField(
        label=_('Department'),
        queryset=Department.objects.filter(is_active=True).order_by('name'),
        empty_label=_('— Select department —'),
    )
    description = forms.CharField(
        label=_('Description'),
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'placeholder': _('Key responsibilities, requirements, etc.'),
        }),
    )
    base_salary = forms.DecimalField(
        label=_('Base salary (UZS)'),
        max_digits=12,
        decimal_places=2,
        min_value=0,
        help_text=_('Monthly base salary in Uzbek soum.'),
        widget=forms.NumberInput(attrs={'placeholder': '10000000', 'step': '100000'}),
    )
    is_active = forms.BooleanField(
        label=_('Active'),
        required=False,
        initial=True,
    )

    # ---- Validation --------------------------------------------------------

    def clean(self):
        """Title must be unique within the chosen department."""
        cleaned = super().clean()
        title = (cleaned.get('title') or '').strip()
        dept = cleaned.get('department')
        if title and dept:
            if Position.objects.filter(title__iexact=title, department=dept).exists():
                self.add_error(
                    'title',
                    _('A position with this title already exists in this department.'),
                )
        return cleaned

    def save(self):
        data = self.cleaned_data
        return Position.objects.create(
            title=data['title'].strip(),
            department=data['department'],
            description=data.get('description', ''),
            base_salary=data['base_salary'],
            is_active=data.get('is_active', True),
        )