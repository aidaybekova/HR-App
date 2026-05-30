"""
Seed the database with realistic fake HR data for development.

Usage:
    python manage.py seed_data
    python manage.py seed_data --clear    # wipe non-superuser data first

Creates:
    - 6 Departments
    - 18 Positions (3 per department)
    - 1 extra HR Admin
    - 6 Managers (one per department, also set as department head)
    - 23 Employees randomly assigned across departments
    All passwords: password123
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from faker import Faker

from accounts.models import Role
from employees.models import Department, Position, Employee

User = get_user_model()
fake = Faker()

# --- Uzbek-flavored seed data ----------------------------------------------

UZBEK_FIRST_NAMES_MALE = [
    'Abdulaziz', 'Akmal', 'Aziz', 'Bahodir', 'Behzod', 'Botir', 'Davron',
    'Diyor', 'Doniyor', 'Elyor', 'Erkin', 'Farrukh', 'Firdavs', 'Iskandar',
    'Jamshid', 'Javohir', 'Komil', 'Murod', 'Nodir', 'Otabek', 'Ravshan',
    'Rustam', 'Sanjar', 'Sardor', 'Sherzod', 'Shohrux', 'Sirojiddin',
    'Sukhrob', 'Temur', 'Ulug\'bek', 'Umid', 'Zafar',
]

UZBEK_FIRST_NAMES_FEMALE = [
    'Aziza', 'Charos', 'Dilbar', 'Dildora', 'Dilfuza', 'Dilnoza', 'Durdona',
    'Feruza', 'Gulbahor', 'Gulchehra', 'Gulnora', 'Iroda', 'Kamola',
    'Lola', 'Madina', 'Malika', 'Marjona', 'Mavluda', 'Maftuna', 'Munira',
    'Nargiza', 'Nasiba', 'Nilufar', 'Nodira', 'Sabina', 'Sevara', 'Shahnoza',
    'Shahzoda', 'Sitora', 'Umida', 'Yulduz', 'Zilola', 'Zukhra',
]

UZBEK_LAST_NAMES = [
    'Abdullayev', 'Akhmedov', 'Alimov', 'Aliyev', 'Azimov', 'Boboyev',
    'Egamberdiev', 'Ergashev', 'Hamidov', 'Ibragimov', 'Islomov', 'Ismoilov',
    'Jo\'rayev', 'Kamilov', 'Karimov', 'Kasimov', 'Khodjayev', 'Mahmudov',
    'Maxmudov', 'Mirzayev', 'Murodov', 'Nazarov', 'Niyozov', 'Olimov',
    'Qodirov', 'Rakhimov', 'Rashidov', 'Rasulov', 'Saidov', 'Salimov',
    'Sattorov', 'Sharipov', 'Tashkentov', 'Tursunov', 'Usmonov', 'Yo\'ldoshev',
    'Yusupov', 'Zokirov',
]

VILOYATS = [
    'Toshkent shahri', 'Toshkent viloyati', 'Samarqand viloyati',
    'Buxoro viloyati', 'Andijon viloyati', 'Farg\'ona viloyati',
    'Namangan viloyati', 'Qashqadaryo viloyati', 'Surxondaryo viloyati',
    'Xorazm viloyati', 'Navoiy viloyati', 'Jizzax viloyati',
    'Sirdaryo viloyati',
]

TUMANS_BY_VILOYAT = {
    'Toshkent shahri': ['Chilonzor', 'Yunusobod', 'Mirzo Ulug\'bek',
                        'Yashnobod', 'Shayxontohur', 'Olmazor', 'Mirobod'],
    'default': ['Markaz', 'Shimoliy', 'Janubiy', 'G\'arbiy', 'Sharqiy'],
}

# --- Departments + positions blueprint --------------------------------------

DEPARTMENTS = [
    {
        'name': 'Information Technology',
        'code': 'IT',
        'description': 'Software development, infrastructure, and IT support.',
        'positions': [
            ('Senior Software Engineer',  Decimal('18000000')),
            ('Software Engineer',         Decimal('12000000')),
            ('Junior Developer',          Decimal('7000000')),
            ('DevOps Engineer',           Decimal('16000000')),
        ],
    },
    {
        'name': 'Human Resources',
        'code': 'HR',
        'description': 'Recruitment, employee relations, and HR operations.',
        'positions': [
            ('HR Manager',                Decimal('14000000')),
            ('HR Specialist',             Decimal('9000000')),
            ('Recruiter',                 Decimal('8500000')),
        ],
    },
    {
        'name': 'Finance & Accounting',
        'code': 'FIN',
        'description': 'Accounting, financial planning, and reporting.',
        'positions': [
            ('Chief Accountant',          Decimal('17000000')),
            ('Accountant',                Decimal('10000000')),
            ('Financial Analyst',         Decimal('13000000')),
        ],
    },
    {
        'name': 'Sales & Marketing',
        'code': 'SAL',
        'description': 'Sales, marketing campaigns, and customer acquisition.',
        'positions': [
            ('Sales Manager',             Decimal('15000000')),
            ('Sales Representative',      Decimal('8000000')),
            ('Marketing Specialist',      Decimal('9500000')),
        ],
    },
    {
        'name': 'Operations',
        'code': 'OPS',
        'description': 'Day-to-day operations and logistics.',
        'positions': [
            ('Operations Manager',        Decimal('14500000')),
            ('Operations Specialist',     Decimal('8500000')),
        ],
    },
    {
        'name': 'Customer Support',
        'code': 'CS',
        'description': 'Customer service and support operations.',
        'positions': [
            ('Support Team Lead',         Decimal('11000000')),
            ('Support Specialist',        Decimal('6500000')),
            ('Customer Success Manager',  Decimal('12000000')),
        ],
    },
]


def random_uzbek_name():
    """Return (first_name, last_name, gender)."""
    if random.random() < 0.55:
        first = random.choice(UZBEK_FIRST_NAMES_MALE)
        gender = 'M'
    else:
        first = random.choice(UZBEK_FIRST_NAMES_FEMALE)
        gender = 'F'
    last = random.choice(UZBEK_LAST_NAMES)
    return first, last, gender


def random_pinfl():
    """Generate a 14-digit PINFL (not real, just realistic format)."""
    return ''.join(str(random.randint(0, 9)) for _ in range(14))


def random_phone():
    """Generate an Uzbek mobile phone number: +998 9X XXX XX XX."""
    operator = random.choice(['90', '91', '93', '94', '95', '97', '99', '88', '33'])
    rest = ''.join(str(random.randint(0, 9)) for _ in range(7))
    return f'+998{operator}{rest}'


def random_hire_date():
    """Random hire date in the last 5 years."""
    days_back = random.randint(30, 5 * 365)
    return date.today() - timedelta(days=days_back)


def random_dob():
    """Random date of birth, employee aged 22-55."""
    age = random.randint(22, 55)
    days_offset = random.randint(0, 364)
    return date.today() - timedelta(days=age * 365 + days_offset)


def random_address():
    viloyat = random.choice(VILOYATS)
    tumans = TUMANS_BY_VILOYAT.get(viloyat, TUMANS_BY_VILOYAT['default'])
    tuman = random.choice(tumans)
    street = fake.street_address()
    return viloyat, tuman, street


def email_from_name(first, last, used):
    """Generate a unique-ish email."""
    base = f'{first}.{last}'.lower().replace("'", "").replace(' ', '')
    candidate = f'{base}@pdp.uz'
    n = 1
    while candidate in used:
        n += 1
        candidate = f'{base}{n}@pdp.uz'
    used.add(candidate)
    return candidate


class Command(BaseCommand):
    help = 'Seed the database with realistic fake HR data.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Delete all non-superuser data before seeding.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options['clear']:
            self.stdout.write(self.style.WARNING('Clearing existing data...'))
            Employee.objects.all().delete()
            Position.objects.all().delete()
            Department.objects.all().delete()
            # Keep superusers, delete everyone else
            User.objects.filter(is_superuser=False).delete()
            self.stdout.write(self.style.SUCCESS('  Cleared.'))

        # ---- Departments ----
        self.stdout.write('Creating departments...')
        dept_objs = {}
        for d in DEPARTMENTS:
            dept, created = Department.objects.get_or_create(
                code=d['code'],
                defaults={'name': d['name'], 'description': d['description']},
            )
            dept_objs[d['code']] = dept
            mark = '+' if created else '='
            self.stdout.write(f'  {mark} {dept.name} ({dept.code})')

        # ---- Positions ----
        self.stdout.write('Creating positions...')
        position_objs = {}  # {dept_code: [positions]}
        for d in DEPARTMENTS:
            position_objs[d['code']] = []
            for title, salary in d['positions']:
                pos, created = Position.objects.get_or_create(
                    title=title,
                    department=dept_objs[d['code']],
                    defaults={'base_salary': salary},
                )
                position_objs[d['code']].append(pos)
                mark = '+' if created else '='
                self.stdout.write(f'  {mark} {pos.title} ({pos.department.code})')

        # ---- Users + employees ----
        used_emails = set(User.objects.values_list('email', flat=True))
        emp_counter = 1

        def next_emp_id():
            nonlocal emp_counter
            eid = f'EMP{emp_counter:04d}'
            emp_counter += 1
            return eid

        def create_user(first, last, gender, role):
            email = email_from_name(first, last, used_emails)
            user = User.objects.create_user(
                email=email,
                password='password123',
                first_name=first,
                last_name=last,
                role=role,
                phone=random_phone(),
            )
            return user

        def create_employee(user, gender, dept, position, manager=None):
            viloyat, tuman, street = random_address()
            return Employee.objects.create(
                user=user,
                employee_id=next_emp_id(),
                pinfl=random_pinfl(),
                passport_series=random.choice(['AA', 'AB', 'AC', 'AD']),
                passport_number=''.join(str(random.randint(0, 9)) for _ in range(7)),
                stir=''.join(str(random.randint(0, 9)) for _ in range(9)),
                date_of_birth=random_dob(),
                gender=gender,
                viloyat=viloyat,
                tuman=tuman,
                address=street,
                department=dept,
                position=position,
                manager=manager,
                status=Employee.Status.ACTIVE,
                hire_date=random_hire_date(),
                emergency_name=f'{random.choice(UZBEK_FIRST_NAMES_FEMALE)} {user.last_name}',
                emergency_phone=random_phone(),
            )

        # 1 extra HR Admin
        self.stdout.write('Creating HR admins...')
        first, last, gender = random_uzbek_name()
        hr_user = create_user(first, last, gender, Role.HR_ADMIN)
        hr_user.is_staff = True
        hr_user.save()
        hr_dept = dept_objs['HR']
        hr_position = position_objs['HR'][0]  # HR Manager
        create_employee(hr_user, gender, hr_dept, hr_position)
        self.stdout.write(f'  + {hr_user.email}')

        # 6 Managers — one per department (also set as department head)
        self.stdout.write('Creating managers...')
        managers_by_dept = {}
        for d in DEPARTMENTS:
            first, last, gender = random_uzbek_name()
            mgr_user = create_user(first, last, gender, Role.MANAGER)
            dept = dept_objs[d['code']]
            # Manager gets the top position of their department
            top_position = position_objs[d['code']][0]
            mgr_emp = create_employee(mgr_user, gender, dept, top_position)
            dept.head = mgr_user
            dept.save()
            managers_by_dept[d['code']] = mgr_emp
            self.stdout.write(f'  + {mgr_user.email} ({dept.code})')

        # ~23 regular Employees — randomly assigned
        self.stdout.write('Creating employees...')
        TARGET_EMPLOYEES = 23
        dept_codes = list(dept_objs.keys())
        for _ in range(TARGET_EMPLOYEES):
            first, last, gender = random_uzbek_name()
            emp_user = create_user(first, last, gender, Role.EMPLOYEE)
            dept_code = random.choice(dept_codes)
            dept = dept_objs[dept_code]
            # Pick a non-top position (regular employees aren't managers)
            available_positions = position_objs[dept_code][1:] or position_objs[dept_code]
            position = random.choice(available_positions)
            manager = managers_by_dept[dept_code]
            create_employee(emp_user, gender, dept, position, manager=manager)
            self.stdout.write(f'  + {emp_user.email} -> {dept.code} / {position.title}')

        # Summary
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS('=' * 50))
        self.stdout.write(self.style.SUCCESS('Seed complete!'))
        self.stdout.write(self.style.SUCCESS(f'  Departments: {Department.objects.count()}'))
        self.stdout.write(self.style.SUCCESS(f'  Positions:   {Position.objects.count()}'))
        self.stdout.write(self.style.SUCCESS(f'  Users:       {User.objects.count()}'))
        self.stdout.write(self.style.SUCCESS(f'  Employees:   {Employee.objects.count()}'))
        self.stdout.write(self.style.SUCCESS('=' * 50))
        self.stdout.write('')
        self.stdout.write('All seeded users have password: password123')