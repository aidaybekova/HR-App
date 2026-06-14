from django.conf import settings
from django.db import models
from django.utils.translation import gettext, gettext_lazy as _


class Department(models.Model):
    """A department in the company (e.g. IT, HR, Finance)."""

    name = models.CharField(_('name'), max_length=100, unique=True)
    code = models.CharField(
        _('code'),
        max_length=10,
        unique=True,
        help_text=_('Short code, e.g. IT, HR, FIN'),
    )
    description = models.TextField(_('description'), blank=True)
    parent = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='children',
        verbose_name=_('parent department'),
    )
    head = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='headed_departments',
        verbose_name=_('department head'),
    )

    is_active = models.BooleanField(_('active'), default=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        verbose_name = _('department')
        verbose_name_plural = _('departments')
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.code})'

    @property
    def translated_name(self):
        """Department names are stored canonically (English) in the DB. Pass the
        stored name through gettext so it renders in the active language when a
        translation exists (see the department entries in locale/*/LC_MESSAGES).
        Names without a translation fall back to the canonical value."""
        return gettext(self.name)


class Position(models.Model):
    """A job position within a department (e.g. Senior Developer, HR Manager)."""

    title = models.CharField(_('title'), max_length=100)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='positions',
        verbose_name=_('department'),
    )
    description = models.TextField(_('description'), blank=True)
    base_salary = models.DecimalField(
        _('base salary'),
        max_digits=12,
        decimal_places=2,
        help_text=_('Monthly base salary in UZS'),
    )

    is_active = models.BooleanField(_('active'), default=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        verbose_name = _('position')
        verbose_name_plural = _('positions')
        ordering = ['department__name', 'title']
        unique_together = [['title', 'department']]

    def __str__(self):
        return f'{self.title} - {self.department.code}'


class Employee(models.Model):
    """An employee profile linked to a User account."""

    class Gender(models.TextChoices):
        MALE   = 'M', _('Male')
        FEMALE = 'F', _('Female')

    class Status(models.TextChoices):
        ACTIVE     = 'ACTIVE',     _('Active')
        PROBATION  = 'PROBATION',  _('Probation')
        ON_LEAVE   = 'ON_LEAVE',   _('On Leave')
        TERMINATED = 'TERMINATED', _('Terminated')

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='employee',
        verbose_name=_('user account'),
    )
    employee_id = models.CharField(_('employee ID'), max_length=20, unique=True)

    # Personal — Uzbekistan-specific
    pinfl = models.CharField(
        _('PINFL (JSHSHIR)'),
        max_length=14,
        unique=True,
        null=True, blank=True,
    )
    passport_series = models.CharField(_('passport series'), max_length=2, blank=True)
    passport_number = models.CharField(_('passport number'), max_length=10, blank=True)
    stir = models.CharField(_('tax ID (STIR)'), max_length=20, blank=True)
    date_of_birth = models.DateField(_('date of birth'), null=True, blank=True)
    gender = models.CharField(
        _('gender'),
        max_length=1,
        choices=Gender.choices,
        blank=True,
    )

    # Address (Uzbek admin divisions)
    viloyat = models.CharField(_('region (viloyat)'), max_length=100, blank=True)
    tuman = models.CharField(_('district (tuman)'), max_length=100, blank=True)
    address = models.TextField(_('address'), blank=True)

    # Employment
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='employees',
        verbose_name=_('department'),
    )
    position = models.ForeignKey(
        Position,
        on_delete=models.PROTECT,
        related_name='employees',
        verbose_name=_('position'),
    )
    manager = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='direct_reports',
        verbose_name=_('manager'),
    )
    status = models.CharField(
        _('status'),
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    hire_date = models.DateField(_('hire date'))
    termination_date = models.DateField(
        _('termination date'),
        null=True, blank=True,
    )

    # Emergency contact
    emergency_name = models.CharField(
        _('emergency contact name'),
        max_length=200,
        blank=True,
    )
    emergency_phone = models.CharField(
        _('emergency contact phone'),
        max_length=20,
        blank=True,
    )

    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        verbose_name = _('employee')
        verbose_name_plural = _('employees')
        ordering = ['employee_id']

    def __str__(self):
        return f'{self.employee_id} - {self.user.full_name}'

    @property
    def full_name(self):
        return self.user.full_name