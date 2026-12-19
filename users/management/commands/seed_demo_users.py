from datetime import time
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import BaseCommand, CommandError, call_command
from django.db import DatabaseError, transaction
from django.db.models import Count
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from customers.models import Payment, ServiceRequest
from services.models import Category, ServiceListing
from servicers.models import ProviderProfile
from users.management.provider_profiles import profile_fields


CUSTOMERS = (
    {
        'username': 'customer1',
        'first_name': 'Aarav',
        'last_name': 'Shrestha',
        'email': 'customer1@example.com',
        'phone_number': '9801111001',
        'location_address': 'Demo customer area: Baneshwor, Kathmandu',
        'image': 'pic1.jpg',
    },
    {
        'username': 'customer2',
        'first_name': 'Nisha',
        'last_name': 'Karki',
        'email': 'customer2@example.com',
        'phone_number': '9801111002',
        'location_address': 'Demo customer area: Patan, Lalitpur',
        'image': 'pic2.jpg',
    },
    {
        'username': 'customer3',
        'first_name': 'Suman',
        'last_name': 'Thapa',
        'email': 'customer3@example.com',
        'phone_number': '9801111003',
        'location_address': 'Demo customer area: Bhaktapur',
        'image': 'pic3.jpg',
    },
    {
        'username': 'customer4',
        'first_name': 'Priya',
        'last_name': 'Gurung',
        'email': 'customer4@example.com',
        'phone_number': '9801111004',
        'location_address': 'Demo customer area: Kirtipur, Kathmandu',
        'image': 'pic4.jpg',
    },
    {
        'username': 'customer5',
        'first_name': 'Maya',
        'last_name': 'Tamang',
        'email': 'customer5@example.com',
        'phone_number': '9801111005',
        'location_address': 'Demo customer area: Thimi, Bhaktapur',
        'image': 'pic5.jpg',
    },
)

# Approximate map anchors for service areas, not verified home addresses.
# Coordinates were looked up with OpenStreetMap Nominatim; © OpenStreetMap
# contributors, ODbL 1.0.
PROVIDERS = (
    {
        'username': 'provider1',
        'first_name': 'Anil',
        'last_name': 'Maharjan',
        'email': 'provider1@example.com',
        'phone_number': '9802222001',
        'area': 'New Baneshwor',
        'city': 'Kathmandu',
        'latitude': '27.6899076',
        'longitude': '85.3356591',
        'image': 'pica.jpg',
        'years_experience': 4,
    },
    {
        'username': 'provider2',
        'first_name': 'Sabina',
        'last_name': 'Shrestha',
        'email': 'provider2@example.com',
        'phone_number': '9802222002',
        'area': 'Koteshwor',
        'city': 'Kathmandu',
        'latitude': '27.6755462',
        'longitude': '85.3383181',
        'image': 'picb.jpg',
        'years_experience': 6,
    },
    {
        'username': 'provider3',
        'first_name': 'Ramesh',
        'last_name': 'Karki',
        'email': 'provider3@example.com',
        'phone_number': '9802222003',
        'area': 'Boudha',
        'city': 'Kathmandu',
        'latitude': '27.7204977',
        'longitude': '85.3604163',
        'image': 'picc.jpg',
        'years_experience': 5,
    },
    {
        'username': 'provider4',
        'first_name': 'Deepa',
        'last_name': 'Gurung',
        'email': 'provider4@example.com',
        'phone_number': '9802222004',
        'area': 'Maharajgunj',
        'city': 'Kathmandu',
        'latitude': '27.7282131',
        'longitude': '85.3245512',
        'image': 'picd.jpg',
        'years_experience': 8,
    },
    {
        'username': 'provider5',
        'first_name': 'Milan',
        'last_name': 'Tamang',
        'email': 'provider5@example.com',
        'phone_number': '9802222005',
        'area': 'Kalanki',
        'city': 'Kathmandu',
        'latitude': '27.6956114',
        'longitude': '85.2796064',
        'image': 'pice.jpg',
        'years_experience': 3,
    },
    {
        'username': 'provider6',
        'first_name': 'Suresh',
        'last_name': 'Shrestha',
        'email': 'provider6@example.com',
        'phone_number': '9802222006',
        'area': 'Patan',
        'city': 'Lalitpur',
        'latitude': '27.6765635',
        'longitude': '85.3166069',
        'image': 'picf.jpg',
        'years_experience': 7,
    },
    {
        'username': 'provider7',
        'first_name': 'Kamala',
        'last_name': 'Rai',
        'email': 'provider7@example.com',
        'phone_number': '9802222007',
        'area': 'Jawalakhel',
        'city': 'Lalitpur',
        'latitude': '27.6724402',
        'longitude': '85.3133757',
        'image': 'picg.jpg',
        'years_experience': 9,
    },
    {
        'username': 'provider8',
        'first_name': 'Bikash',
        'last_name': 'Thapa',
        'email': 'provider8@example.com',
        'phone_number': '9802222008',
        'area': 'Thimi',
        'city': 'Bhaktapur',
        'latitude': '27.6732593',
        'longitude': '85.3864013',
        'image': 'pich.jpg',
        'years_experience': 5,
    },
    {
        'username': 'provider9',
        'first_name': 'Nabin',
        'last_name': 'Magar',
        'email': 'provider9@example.com',
        'phone_number': '9802222009',
        'area': 'Kirtipur',
        'city': 'Kathmandu',
        'latitude': '27.6766640',
        'longitude': '85.2782438',
        'image': 'pici.jpg',
        'years_experience': 10,
    },
    {
        'username': 'provider10',
        'first_name': 'Pema',
        'last_name': 'Sherpa',
        'email': 'provider10@example.com',
        'phone_number': '9802222010',
        'area': 'Sallaghari',
        'city': 'Bhaktapur',
        'latitude': '27.6732650',
        'longitude': '85.4073497',
        'image': 'picj.jpg',
        'years_experience': 6,
    },
)

BACKGROUND_COLORS = (
    (228, 239, 234),
    (238, 232, 220),
    (224, 235, 244),
    (244, 230, 225),
    (232, 229, 244),
)
SKIN_COLORS = (
    (177, 119, 82),
    (202, 145, 105),
    (146, 91, 62),
    (222, 169, 127),
    (164, 107, 76),
)
SHIRT_COLORS = (
    (20, 91, 80),
    (39, 101, 135),
    (176, 112, 52),
    (100, 79, 133),
    (58, 112, 90),
)
HAIR_COLORS = (
    (37, 31, 28),
    (57, 42, 34),
    (28, 35, 38),
)


def _draw_demo_avatar(path, seed):
    background = BACKGROUND_COLORS[seed % len(BACKGROUND_COLORS)]
    skin = SKIN_COLORS[seed % len(SKIN_COLORS)]
    shirt = SHIRT_COLORS[seed % len(SHIRT_COLORS)]
    hair = HAIR_COLORS[seed % len(HAIR_COLORS)]
    image = Image.new('RGB', (512, 512), background)
    draw = ImageDraw.Draw(image)

    draw.ellipse((26, 22, 486, 482), fill=tuple(
        min(255, component + 10) for component in background
    ))
    draw.ellipse((108, 343, 404, 610), fill=shirt)
    draw.rounded_rectangle((219, 300, 293, 382), radius=25, fill=skin)
    draw.ellipse((153, 93, 359, 333), fill=skin)

    hairline = 106 + (seed % 4) * 7
    draw.pieslice((145, hairline, 367, 286), start=180, end=360, fill=hair)
    if seed % 3 == 0:
        draw.ellipse((133, 153, 179, 301), fill=hair)
        draw.ellipse((332, 153, 378, 301), fill=hair)
    elif seed % 3 == 1:
        draw.polygon(
            [(151, 185), (160, 116), (210, 80), (298, 84), (356, 137),
             (355, 174), (319, 147), (264, 133), (214, 154), (175, 193)],
            fill=hair,
        )
    else:
        draw.ellipse((143, 85, 368, 176), fill=hair)
        draw.rectangle((148, 129, 175, 221), fill=hair)
        draw.rectangle((337, 128, 364, 220), fill=hair)

    eye_y = 222 + (seed % 2) * 4
    draw.ellipse((203, eye_y, 216, eye_y + 11), fill=(42, 36, 34))
    draw.ellipse((296, eye_y, 309, eye_y + 11), fill=(42, 36, 34))
    draw.line((195, eye_y - 10, 219, eye_y - 14), fill=hair, width=5)
    draw.line((293, eye_y - 14, 318, eye_y - 9), fill=hair, width=5)
    draw.line((256, eye_y + 10, 249, eye_y + 48, 263, eye_y + 51),
              fill=(130, 82, 61), width=4)
    draw.arc((226, 267, 286, 303), start=12, end=168, fill=(111, 58, 52), width=4)

    if seed % 4 == 2:
        draw.arc((185, 202, 230, 240), start=190, end=350, fill=hair, width=3)
        draw.arc((282, 202, 327, 240), start=190, end=350, fill=hair, width=3)
    draw.rounded_rectangle((31, 32, 176, 66), radius=15, fill=(255, 255, 255))
    draw.text((47, 42), 'DEMO AVATAR', fill=(16, 72, 63), font=ImageFont.load_default())
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format='JPEG', quality=88, optimize=True)


class Command(BaseCommand):
    help = (
        'Create five customer and ten provider demo accounts. Existing accounts '
        'are backed up before any account cleanup.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--clean-existing-customer-provider-accounts',
            action='store_true',
            help=(
                'Also remove all non-staff CUSTOMER and SERVICER accounts. '
                'Customer bookings with protected payments cause a safe abort.'
            ),
        )

    def handle(self, *args, **options):
        user_model = get_user_model()
        all_demo_users = CUSTOMERS + PROVIDERS
        demo_usernames = [item['username'] for item in all_demo_users]

        services_by_category = self._available_services()
        assignments = self._assign_services(services_by_category)
        self._validate_passwords(user_model)
        targets = self._deletion_targets(
            user_model,
            demo_usernames,
            options['clean_existing_customer_provider_accounts'],
        )
        self._ensure_no_protected_payments(targets)

        backup_path = self._create_database_backup()
        self.stdout.write(f'Database backup created: {backup_path}')
        self._ensure_profile_images()

        previous_counts = dict(
            targets.values('role').annotate(total=Count('pk')).values_list(
                'role', 'total'
            )
        )
        with transaction.atomic():
            targets.delete()
            customer_users = self._create_customers(user_model)
            provider_users = self._create_providers(
                user_model,
                assignments,
            )
            self._verify_seeded_data(customer_users, provider_users, assignments)

        self.stdout.write(self.style.SUCCESS(
            'Removed accounts before seeding: '
            f'{previous_counts.get("CUSTOMER", 0)} customers, '
            f'{previous_counts.get("SERVICER", 0)} providers.'
        ))
        self._write_report(provider_users)
        self.stdout.write(self.style.SUCCESS(
            'Seed complete: 5 customer accounts, 10 provider accounts, '
            'and 15 profile images.'
        ))
        self.stdout.write(
            'Provider profiles are Draft and are not visible to customers until '
            'real verification documents are submitted and approved.'
        )
        self.stdout.write(
            'Approximate service-area coordinates are sourced from '
            'OpenStreetMap Nominatim; © OpenStreetMap contributors, ODbL 1.0.'
        )

    def _available_services(self):
        services = list(
            ServiceListing.objects.filter(
                is_active=True,
                is_provider_submitted=False,
            ).select_related('category').order_by('category__name', 'name', 'pk')
        )
        services_by_category = {}
        for service in services:
            services_by_category.setdefault(service.category, []).append(service)

        if not services_by_category:
            raise CommandError(
                'No active catalogue services exist. Add or activate a real '
                'service under an existing category before seeding providers.'
            )
        return services_by_category

    @staticmethod
    def _assign_services(services_by_category):
        categories = sorted(
            services_by_category,
            key=lambda category: (category.name.casefold(), category.pk),
        )
        selected_categories = categories[:5]
        base_count, remainder = divmod(len(PROVIDERS), len(selected_categories))
        assignments = []
        for category_index, category in enumerate(selected_categories):
            provider_count = base_count + (category_index < remainder)
            available_services = services_by_category[category]
            for service_index in range(provider_count):
                assignments.append((
                    category,
                    available_services[service_index % len(available_services)],
                ))
        return assignments

    @staticmethod
    def _validate_passwords(user_model):
        if not settings.DEMO_SEED_PASSWORD:
            raise CommandError('Set DEMO_SEED_PASSWORD in .env before creating local accounts.')
        for account in CUSTOMERS + PROVIDERS:
            user = user_model(username=account['username'])
            try:
                validate_password(settings.DEMO_SEED_PASSWORD, user)
            except ValidationError as error:
                raise CommandError(
                    f'The requested demo password does not meet the configured '
                    f'policy for {account["username"]}: {error.messages}'
                ) from error

    def _deletion_targets(self, user_model, usernames, clean_all):
        conflicts = user_model.objects.filter(username__in=usernames).exclude(
            role__in=('CUSTOMER', 'SERVICER'),
            is_staff=False,
            is_superuser=False,
        )
        if conflicts.exists():
            raise CommandError(
                'A requested demo username belongs to an administrator or a '
                'different account role. No accounts were changed.'
            )

        if clean_all:
            return user_model.objects.filter(
                role__in=('CUSTOMER', 'SERVICER'),
                is_staff=False,
                is_superuser=False,
            )
        return user_model.objects.filter(
            username__in=usernames,
            role__in=('CUSTOMER', 'SERVICER'),
            is_staff=False,
            is_superuser=False,
        )

    @staticmethod
    def _ensure_no_protected_payments(targets):
        user_ids = list(targets.values_list('pk', flat=True))
        customer_requests = ServiceRequest.objects.filter(
            customer_id__in=user_ids,
            customer__role='CUSTOMER',
        )
        protected_payments = Payment.objects.filter(
            service_request__in=customer_requests,
        ).count()
        if protected_payments:
            raise CommandError(
                f'{protected_payments} payment(s) belong to customer bookings '
                'that would be affected. No accounts were changed; review the '
                'related history before cleaning these accounts.'
            )

    def _create_database_backup(self):
        backup_dir = Path(getattr(
            settings,
            'DEMO_SEED_BACKUP_DIR',
            settings.BASE_DIR / 'backups',
        ))
        backup_dir.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            backup_dir.chmod(0o700)
            with NamedTemporaryFile(
                mode='w',
                encoding='utf-8',
                prefix='kaamsathi-before-demo-seed-',
                suffix='.json.tmp',
                dir=backup_dir,
                delete=False,
            ) as backup_file:
                temp_path = Path(backup_file.name)
                call_command(
                    'dumpdata',
                    natural_foreign=True,
                    natural_primary=True,
                    exclude=('contenttypes', 'auth.permission'),
                    indent=2,
                    stdout=backup_file,
                )
            backup_path = temp_path.with_suffix('')
            temp_path.replace(backup_path)
            backup_path.chmod(0o600)
        except (OSError, DatabaseError, CommandError, UnicodeError) as error:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise CommandError(
                f'Could not create the required database backup: {error}'
            ) from error
        return backup_path

    def _ensure_profile_images(self):
        image_sets = (
            ('profile_pictures', CUSTOMERS),
            ('provider_profiles', PROVIDERS),
        )
        created = 0
        for folder, accounts in image_sets:
            for index, account in enumerate(accounts):
                path = Path(settings.MEDIA_ROOT) / folder / account['image']
                if path.exists():
                    try:
                        with Image.open(path) as image:
                            image.verify()
                    except (UnidentifiedImageError, OSError, ValueError) as error:
                        raise CommandError(
                            f'Existing demo image is not a valid image: {path}'
                        ) from error
                    continue
                _draw_demo_avatar(path, index + (0 if folder == 'profile_pictures' else 5))
                created += 1
                self.stdout.write(f'Generated illustrated demo placeholder: {path}')
        self.stdout.write(f'Created {created} missing profile image(s).')

    @staticmethod
    def _create_customers(user_model):
        created = []
        for account in CUSTOMERS:
            user = user_model.objects.create_user(
                username=account['username'],
                email=account['email'],
                password=settings.DEMO_SEED_PASSWORD,
                first_name=account['first_name'],
                last_name=account['last_name'],
                role='CUSTOMER',
                phone_number=account['phone_number'],
                location_address=account['location_address'],
                is_active=True,
            )
            user.profile_picture = f'profile_pictures/{account["image"]}'
            user.save(update_fields=('profile_picture',))
            created.append(user)
        return created

    @staticmethod
    def _create_providers(user_model, assignments):
        created = []
        for account, (category, service) in zip(PROVIDERS, assignments):
            fields = profile_fields(account, service.name)
            user = user_model.objects.create_user(
                username=account['username'],
                email=account['email'],
                password=settings.DEMO_SEED_PASSWORD,
                first_name=account['first_name'],
                last_name=account['last_name'],
                role='SERVICER',
                phone_number=account['phone_number'],
                location_address=fields['service_area'],
                location_source='demo',
                latitude=account['latitude'],
                longitude=account['longitude'],
                is_active=True,
                is_approved=False,
            )
            photo_path = f'provider_profiles/{account["image"]}'
            profile = ProviderProfile.objects.create(
                user=user,
                **fields,
                years_experience=account['years_experience'],
                city=account['city'],
                profile_photo=photo_path,
                application_status=ProviderProfile.ApplicationStatus.DRAFT,
                working_days=[
                    'Sunday',
                    'Monday',
                    'Tuesday',
                    'Wednesday',
                    'Thursday',
                    'Friday',
                ],
                working_start_time=time(9, 0),
                working_end_time=time(17, 0),
            )
            profile.offered_services.add(service)
            created.append((user, profile, category, service))
        return created

    @staticmethod
    def _verify_seeded_data(customer_users, provider_data, assignments):
        user_model = get_user_model()
        if len(customer_users) != 5 or len(provider_data) != 10:
            raise CommandError('Demo account creation did not produce 5/10 users.')

        for user in customer_users + [item[0] for item in provider_data]:
            user.refresh_from_db()
            if not user.check_password(settings.DEMO_SEED_PASSWORD):
                raise CommandError(f'Password hashing check failed for {user.username}.')
            image_field = (
                user.profile_picture
                if user.role == 'CUSTOMER'
                else user.provider_profile.profile_photo
            )
            image_path = Path(settings.MEDIA_ROOT) / image_field.name
            if not image_path.is_file():
                raise CommandError(
                    f'Profile image is missing for {user.username}: {image_path}'
                )
            try:
                with Image.open(image_path) as image:
                    image.verify()
            except (UnidentifiedImageError, OSError, ValueError) as error:
                raise CommandError(
                    f'Profile image is unreadable for {user.username}: {image_path}'
                ) from error

        if len(assignments) != 10 or any(
            not profile.offered_services.filter(
                pk=service.pk,
                category=category,
                is_active=True,
            ).exists()
            for _user, profile, category, service in provider_data
        ):
            raise CommandError(
                'One or more provider service/category relationships are invalid.'
            )

        if user_model.objects.filter(
            username__in=[account['username'] for account in CUSTOMERS]
        ).count() != 5:
            raise CommandError('Customer account count verification failed.')
        if user_model.objects.filter(
            username__in=[account['username'] for account in PROVIDERS]
        ).count() != 10:
            raise CommandError('Provider account count verification failed.')

    def _write_report(self, provider_data):
        grouped = {}
        for user, _profile, category, _service in provider_data:
            grouped.setdefault(category.name, []).append(user.username)

        self.stdout.write('Provider distribution by existing service category:')
        for category_name, usernames in grouped.items():
            self.stdout.write(
                f'  {category_name}: {", ".join(usernames)} ({len(usernames)})'
            )

        assignable_category_ids = {
            category.pk for _user, _profile, category, _service in provider_data
        }
        unused_categories = Category.objects.exclude(
            pk__in=assignable_category_ids,
        ).order_by('name')
        for category in unused_categories:
            if not category.services.filter(
                is_active=True,
                is_provider_submitted=False,
            ).exists():
                self.stdout.write(
                    f'  {category.name}: not assigned (no active catalogue services)'
                )
