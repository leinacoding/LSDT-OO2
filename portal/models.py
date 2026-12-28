import os
import secrets
from uuid import uuid4
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.validators import MaxValueValidator, MinValueValidator, validate_slug
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.deconstruct import deconstructible
from PIL import Image, UnidentifiedImageError


MAX_UPLOAD_SIZE = 50 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_UPLOAD_EXTENSIONS = {
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.pdf', '.txt', '.doc', '.docx',
    '.xls', '.xlsx', '.ppt', '.pptx', '.zip', '.mp3', '.wav', '.mp4', '.webm', '.ogg',
}
ADVANCEMENT_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.pdf'}
IMAGE_FORMATS = {
    '.jpg': {'JPEG'},
    '.jpeg': {'JPEG'},
    '.png': {'PNG'},
    '.gif': {'GIF'},
    '.webp': {'WEBP'},
}


def validate_portal_upload(upload):
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValidationError('This file type is not allowed.')
    if upload.size > MAX_UPLOAD_SIZE:
        raise ValidationError('Files must be 50 MB or smaller.')
    expected_formats = IMAGE_FORMATS.get(extension)
    if expected_formats:
        try:
            with Image.open(upload) as image:
                if image.format not in expected_formats:
                    raise ValidationError('The image content does not match its file extension.')
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ValidationError('Images must be 40 megapixels or smaller.')
                image.verify()
        except (OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError) as error:
            raise ValidationError('The uploaded image is invalid.') from error
        finally:
            upload.seek(0)


def validate_portal_image(upload):
    validate_portal_upload(upload)
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in {'.jpg', '.jpeg', '.png', '.gif', '.webp'}:
        raise ValidationError('Choose a JPG, PNG, GIF, or WEBP image.')


def validate_advancement_upload(upload):
    validate_portal_upload(upload)
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in ADVANCEMENT_EXTENSIONS:
        raise ValidationError('Advancements accept only pictures or PDF files.')


@deconstructible
class PrivateMediaStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.PRIVATE_MEDIA_ROOT)


private_storage = PrivateMediaStorage()
IN_PROGRESS_LABEL = 'In Progress'


def make_payment_reference():
    return f'PAY-{uuid4().hex[:12].upper()}'


def make_download_reference():
    return f'DL-{uuid4().hex[:12].upper()}'


def make_withdrawal_reference():
    return f'COM-{uuid4().hex[:12].upper()}'


def make_support_ticket_reference():
    return f'LSDT-TKT-{timezone.localdate().year}-{uuid4().hex[:16].upper()}'


def make_job_ticket_reference():
    return f'LSDT-JOB-{timezone.localdate().year}-{uuid4().hex[:16].upper()}'


def make_categorized_support_ticket_reference(category):
    prefixes = {
        'complaint': 'CMP',
        'payment': 'PAY',
        'download': 'DWN',
        'view_access': 'VIEW',
        'revision': 'REV',
        'general': 'QRY',
        'support': 'TKT',
    }
    prefix = prefixes.get(category, 'TKT')
    return f'LSDT-{prefix}-{timezone.localdate().year}-{uuid4().hex[:16].upper()}'


def make_access_code():
    return f'LSDT-{secrets.token_hex(16).upper()}'


def make_referral_code():
    return secrets.token_urlsafe(12).replace('-', '').replace('_', '').upper()


def make_campaign_code():
    return secrets.token_urlsafe(18).replace('-', '').replace('_', '').upper()


def work_sample_upload(instance, filename):
    return f'workspaces/{instance.profile.user_id}/portfolio/{filename}'


ROLE_RESPONSIBILITIES = {
    'owner': {
        'label': 'Legacy Owner',
        'responsibilities': ['Contact a Super Admin to review this legacy account role'],
        'access': 'Legacy role without administration privileges.',
    },
    'normal_user': {
        'label': 'Normal User',
        'responsibilities': ['Use the public application', 'Manage personal account', 'Submit requests and projects'],
        'access': 'Normal application access only. No owner administration access.',
    },
    'super_admin': {
        'label': 'Super Admin',
        'responsibilities': ['Manage all users and roles', 'Manage all portal content', 'Approve payments', 'Manage system settings'],
        'access': 'Full access to the administration center and protected portal controls.',
    },
    'assistant_admin': {
        'label': 'Assistant Admin',
        'responsibilities': ['Manage catalog content', 'Review project submissions', 'Review payment requests'],
        'access': 'Operational administration without system-owner controls.',
    },
    'manager': {
        'label': 'Manager',
        'responsibilities': ['Coordinate projects', 'Monitor delivery', 'Publish announcements'],
        'access': 'Project and operational management access.',
    },
    'staff': {
        'label': 'Staff',
        'responsibilities': ['Process daily portal work', 'Maintain service information'],
        'access': 'Day-to-day workspace access.',
    },
    'instructor': {
        'label': 'Instructor',
        'responsibilities': ['Prepare learning content', 'Support learners'],
        'access': 'Learning and training workspace access.',
    },
    'developer': {
        'label': 'Developer',
        'responsibilities': ['Build software projects', 'Review technical requirements'],
        'access': 'Technical project workspace access.',
    },
    'designer': {
        'label': 'Designer',
        'responsibilities': ['Design user experiences', 'Prepare visual project work'],
        'access': 'Design project workspace access.',
    },
    'client': {
        'label': 'Client',
        'responsibilities': ['Review projects', 'Submit payment requests', 'Download verified deliverables'],
        'access': 'Own project and verified delivery access.',
    },
    'student': {
        'label': 'Student',
        'responsibilities': ['Explore services', 'Access learning resources'],
        'access': 'Learning and public portal access.',
    },
    'cybersecurity': {
        'label': 'Cyber Online',
        'responsibilities': ['Build a defensive security profile', 'Manage private portfolio samples', 'Browse and apply for approved security roles'],
        'access': 'Cyber Online career workspace access.',
    },
    'employment': {'label': 'Job / Employment', 'responsibilities': ['Manage CV and applications', 'Review employment documents'], 'access': 'Employment workspace access.'},
    'advertiser': {'label': 'Advertisement', 'responsibilities': ['Create advertisements', 'Manage campaigns and media'], 'access': 'Advertisement workspace access.'},
    'freelancer': {'label': 'Freelancer', 'responsibilities': ['Manage services and jobs', 'Submit work and review payments'], 'access': 'Freelancer workspace access.'},
    'creator': {'label': 'Content Creator', 'responsibilities': ['Manage content drafts', 'Publish approved media'], 'access': 'Content creator workspace access.'},
    'custom': {'label': 'Other / Custom', 'responsibilities': ['Use a flexible workspace', 'Communicate with the administrator'], 'access': 'Custom workspace access.'},
    'support': {
        'label': 'Support',
        'responsibilities': ['Assist users', 'Review announcements and project status'],
        'access': 'Customer assistance workspace access.',
    },
}


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('normal_user', 'Normal User'),
        ('super_admin', 'Super Admin'),
        ('assistant_admin', 'Assistant Admin'),
        ('manager', 'Manager'),
        ('staff', 'Staff'),
        ('instructor', 'Instructor'),
        ('developer', 'Developer'),
        ('designer', 'Designer'),
        ('client', 'Client'),
        ('student', 'Student'),
        ('cybersecurity', 'Cyber Online'),
        ('employment', 'Job / Employment'),
        ('advertiser', 'Advertisement'),
        ('freelancer', 'Freelancer'),
        ('creator', 'Content Creator'),
        ('custom', 'Other / Custom'),
        ('support', 'Support'),
    ]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    country_code = models.CharField(max_length=2, blank=True, default='')
    phone_number = models.CharField(max_length=20, blank=True, default='')
    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default='student')
    is_approved = models.BooleanField(default=True)
    is_phone_verified = models.BooleanField(default=False)
    phone_verification_required = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['role'],
                condition=models.Q(role='super_admin'),
                name='one_super_admin_profile',
            ),
        ]

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'

    @property
    def role_details(self):
        return ROLE_RESPONSIBILITIES[self.role]


class UserWorkspace(models.Model):
    AVAILABILITY_CHOICES = [
        ('available', 'Available'),
        ('limited', 'Limited availability'),
        ('busy', 'Currently busy'),
        ('unavailable', 'Unavailable'),
    ]
    NOTIFICATION_CHOICES = [
        ('portal', 'Portal notifications'),
        ('email', 'Email and portal'),
        ('essential', 'Essential updates only'),
    ]
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='user_workspace',
    )
    headline = models.CharField(max_length=160, blank=True)
    summary = models.TextField(blank=True)
    website = models.URLField(blank=True)
    availability = models.CharField(
        max_length=20,
        choices=AVAILABILITY_CHOICES,
        default='available',
    )
    notification_preference = models.CharField(
        max_length=20,
        choices=NOTIFICATION_CHOICES,
        default='portal',
    )
    preferences = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username} member workspace'


class Category(models.Model):
    name = models.CharField(max_length=120)
    icon = models.CharField(max_length=8, default='•')
    logo_url = models.URLField(blank=True, default='')
    logo = models.FileField(upload_to='category-logos/', blank=True, validators=[validate_portal_upload])
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'name']
        verbose_name_plural = 'Categories'

    def __str__(self):
        return self.name

    @property
    def display_logo_url(self):
        if self.logo:
            return self.logo.url
        return self.logo_url


class Service(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='services')
    title = models.CharField(max_length=160)
    subtitle = models.CharField(max_length=220, blank=True)
    description = models.TextField(blank=True)
    image_url = models.URLField(blank=True, default='https://images.unsplash.com/photo-1558655146-d09347e92766?auto=format&fit=crop&w=900&q=80')
    image = models.FileField(upload_to='service-images/', blank=True, validators=[validate_portal_upload])
    is_featured = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['category__order', 'order', 'title']

    def __str__(self):
        return self.title

    @property
    def display_image_url(self):
        if self.image:
            return self.image.url
        return self.image_url or 'https://images.unsplash.com/photo-1558655146-d09347e92766?auto=format&fit=crop&w=900&q=80'

    def get_absolute_url(self):
        return reverse('service_detail', args=[self.pk])


LISTING_IMAGE_STYLE_CHOICES = [
    ('image', 'Standard image'),
    ('3d', '3D card effect'),
]


class DeviceListing(models.Model):
    CONDITION_CHOICES = [('new', 'New'), ('refurbished', 'Refurbished'), ('used', 'Used')]
    MACHINE_TYPE_CHOICES = [
        ('laptop', 'Laptop'),
        ('desktop', 'Desktop'),
        ('printer', 'Printer'),
        ('monitor', 'Monitor'),
        ('accessory', 'Computer accessory'),
        ('other', 'Other'),
    ]
    title = models.CharField(max_length=160)
    machine_type = models.CharField(max_length=20, choices=MACHINE_TYPE_CHOICES, default='laptop', verbose_name='Machine type')
    brand = models.CharField(max_length=80, blank=True)
    model = models.CharField(max_length=120, blank=True)
    processor = models.CharField(max_length=120, blank=True)
    ram = models.CharField(max_length=80, blank=True, verbose_name='RAM')
    storage = models.CharField(max_length=120, blank=True)
    description = models.CharField(
        max_length=500,
        blank=True,
        help_text='Short public description, up to 500 characters.',
    )
    specifications = models.TextField(blank=True)
    location = models.CharField(max_length=160, blank=True)
    condition = models.CharField(max_length=20, choices=CONDITION_CHOICES, default='new')
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    stock_quantity = models.PositiveIntegerField(default=1)
    is_available = models.BooleanField(default=True, verbose_name='Available')
    is_sold = models.BooleanField(default=False, verbose_name='Sold')
    image = models.FileField(upload_to='device-listings/', blank=True, validators=[validate_portal_image])
    image_url = models.URLField(blank=True, default='')
    image_display_style = models.CharField(
        max_length=8,
        choices=LISTING_IMAGE_STYLE_CHOICES,
        default='image',
        help_text='Choose a standard image or a visual 3D card effect.',
    )
    action_url = models.URLField(blank=True, default='', help_text='Optional purchase or inquiry page link.')
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', 'title']

    def __str__(self):
        return self.title

    @property
    def display_image_url(self):
        if self.image:
            return self.image.url
        return self.image_url or 'https://images.unsplash.com/photo-1558655146-d09347e92766?auto=format&fit=crop&w=900&q=80'


class HomePageTraffic(models.Model):
    DEVICE_TYPE_CHOICES = [
        ('mobile', 'Mobile'),
        ('tablet', 'Tablet'),
        ('desktop', 'Desktop'),
        ('other', 'Other'),
    ]
    date = models.DateField()
    device_type = models.CharField(max_length=10, choices=DEVICE_TYPE_CHOICES)
    page_views = models.PositiveIntegerField(default=0)
    unique_daily_sessions = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-date', 'device_type']
        constraints = [
            models.UniqueConstraint(
                fields=['date', 'device_type'],
                name='unique_homepage_traffic_date_device',
            ),
        ]


class RepairService(models.Model):
    REPAIR_TYPE_CHOICES = [
        ('laptop', 'Laptop repair'),
        ('desktop', 'Desktop repair'),
        ('printer', 'Printer repair'),
        ('networking', 'Networking repair'),
        ('software', 'Software support'),
        ('other', 'Other'),
    ]
    title = models.CharField(max_length=160)
    repair_type = models.CharField(max_length=20, choices=REPAIR_TYPE_CHOICES, default='other', verbose_name='Repair type')
    device_types = models.CharField(max_length=220)
    description = models.TextField(help_text='Short public description; keep it to 500 characters or fewer.')
    starting_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    turnaround = models.CharField(max_length=120, blank=True)
    location = models.CharField(max_length=160, blank=True)
    is_available = models.BooleanField(default=True, verbose_name='Available')
    image = models.FileField(upload_to='repair-services/', blank=True, validators=[validate_portal_image])
    image_url = models.URLField(blank=True, default='')
    image_display_style = models.CharField(
        max_length=8,
        choices=LISTING_IMAGE_STYLE_CHOICES,
        default='image',
        help_text='Choose a standard image or a visual 3D card effect.',
    )
    action_url = models.URLField(blank=True, default='', help_text='Optional repair booking or inquiry page link.')
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', 'title']

    def __str__(self):
        return self.title

    @property
    def display_image_url(self):
        if self.image:
            return self.image.url
        return self.image_url or 'https://images.unsplash.com/photo-1558655146-d09347e92766?auto=format&fit=crop&w=900&q=80'


class DigitalListing(models.Model):
    TYPE_CHOICES = [('digital', 'Digital product'), ('physical', 'Physical product'), ('support', 'Support package')]
    CATEGORY_CHOICES = [
        ('accessory', 'Computer accessory'),
        ('software', 'Software'),
        ('networking', 'Networking equipment'),
        ('technical-support', 'Technical support'),
        ('other', 'Other'),
    ]
    title = models.CharField(max_length=160)
    listing_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='digital')
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default='other')
    description = models.TextField(help_text='Short public description; keep it to 500 characters or fewer.')
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    stock_quantity = models.PositiveIntegerField(default=1)
    location = models.CharField(max_length=160, blank=True)
    is_available = models.BooleanField(default=True, verbose_name='Available')
    image = models.FileField(upload_to='digital-listings/', blank=True, validators=[validate_portal_image])
    image_url = models.URLField(blank=True, default='')
    image_display_style = models.CharField(
        max_length=8,
        choices=LISTING_IMAGE_STYLE_CHOICES,
        default='image',
        help_text='Choose a standard image or a visual 3D card effect.',
    )
    action_url = models.URLField(blank=True, default='', help_text='Optional product, checkout, or support page link.')
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', 'title']

    def __str__(self):
        return self.title

    @property
    def display_image_url(self):
        if self.image:
            return self.image.url
        return self.image_url or 'https://images.unsplash.com/photo-1558655146-d09347e92766?auto=format&fit=crop&w=900&q=80'


class Project(models.Model):
    title = models.CharField(max_length=160)
    client = models.CharField(max_length=120, blank=True)
    summary = models.TextField()
    image_url = models.URLField(default='https://images.unsplash.com/photo-1558655146-d09347e92766?auto=format&fit=crop&w=900&q=80')
    is_paid = models.BooleanField(default=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    services = models.ManyToManyField(Service, blank=True, related_name='projects')
    download_file = models.FileField(storage=private_storage, upload_to='project-deliverables/', blank=True, validators=[validate_portal_upload])
    download_ready = models.BooleanField(
        default=False,
        help_text='Enable only after the project deliverable is complete and ready for users.',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    @property
    def has_download_file(self):
        return bool(
            self.download_file
            and self.download_file.storage.exists(self.download_file.name)
        )


def available_project_deliverables(limit=8):
    available = []
    projects = Project.objects.filter(download_ready=True).exclude(download_file='').order_by('-created_at')
    for project in projects:
        if project.has_download_file:
            available.append(project)
            if len(available) == limit:
                break
    return available


class Payment(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('paid', 'Paid'), ('failed', 'Failed'), ('cancelled', 'Cancelled')]
    CODE_DELIVERY_CHANNEL_CHOICES = [
        ('email', 'Gmail / email'),
        ('whatsapp', 'WhatsApp'),
        ('sms', 'SMS'),
        ('facebook', 'Facebook Messenger'),
        ('other', 'Other'),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True)
    proposal = models.ForeignKey(
        'ProjectProposal',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='payments',
    )
    download_request = models.ForeignKey(
        'DownloadRequest',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='payments',
    )
    reference = models.CharField(max_length=80, unique=True, default=make_payment_reference)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    access_code = models.CharField(max_length=80, blank=True, default='')
    checkout_request_id = models.CharField(max_length=100, null=True, blank=True, unique=True)
    merchant_request_id = models.CharField(max_length=100, null=True, blank=True, unique=True)
    mpesa_phone_number = models.CharField(max_length=20, blank=True, default='')
    mpesa_request_started_at = models.DateTimeField(null=True, blank=True)
    mpesa_receipt_number = models.CharField(max_length=40, blank=True, default='')
    result_code = models.IntegerField(null=True, blank=True)
    result_description = models.CharField(max_length=255, blank=True, default='')
    code_delivery_channel = models.CharField(
        max_length=20,
        choices=CODE_DELIVERY_CHANNEL_CHOICES,
        default='email',
    )
    code_delivery_target = models.CharField(max_length=255, blank=True, default='')
    code_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'project'], name='unique_payment_per_user_project'),
            models.UniqueConstraint(
                fields=['user', 'proposal'],
                condition=models.Q(proposal__isnull=False),
                name='unique_payment_per_user_proposal',
            ),
            models.CheckConstraint(
                condition=~(models.Q(project__isnull=False) & models.Q(proposal__isnull=False)),
                name='payment_single_job_target',
            ),
            models.UniqueConstraint(
                fields=['mpesa_receipt_number'],
                condition=~models.Q(mpesa_receipt_number=''),
                name='unique_nonempty_mpesa_receipt',
            ),
        ]


class ProjectProposal(models.Model):
    STATUS_CHOICES = [
        ('submitted', 'Submitted'),
        ('under_review', 'Under Review'),
        ('approved', 'Approved'),
        ('assigned', 'Assigned'),
        ('in_progress', IN_PROGRESS_LABEL),
        ('on_hold', 'On Hold'),
        ('revision_requested', 'Revision Requested'),
        ('disputed', 'Disputed'),
        ('completed', 'Completed'),
        ('awaiting_payment', 'Awaiting Payment'),
        ('paid', 'Paid'),
        ('access_authorized', 'Access Authorized'),
        ('delivered', 'Delivered'),
        ('refunded', 'Refunded'),
        ('cancelled', 'Cancelled'),
        ('rejected', 'Rejected'),
    ]
    COMMUNICATION_CHANNEL_CHOICES = [
        ('phone', 'SMS'),
        ('whatsapp', 'WhatsApp'),
        ('email', 'Gmail / Email'),
        ('portal', 'Portal messages'),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='project_proposals')
    services = models.ManyToManyField(Service, blank=True, related_name='proposals')
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_project_proposals',
    )
    ticket_reference = models.CharField(max_length=48, unique=True, blank=True, editable=False)
    title = models.CharField(max_length=180)
    summary = models.CharField(max_length=260, blank=True)
    details = models.TextField(blank=True)
    attachment = models.FileField(storage=private_storage, upload_to='project-proposals/', blank=True, validators=[validate_portal_upload])
    preferred_contact_channel = models.CharField(
        max_length=20,
        choices=COMMUNICATION_CHANNEL_CHOICES,
        default='portal',
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    expected_completion_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='submitted')
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.ticket_reference:
            self.ticket_reference = make_job_ticket_reference()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'ticket_reference'}
        super().save(*args, **kwargs)


def available_contact_channel_choices(user):
    available_channels = set()
    if getattr(user, 'is_authenticated', False) and (getattr(user, 'email', '') or '').strip():
        available_channels.add('email')
    if getattr(user, 'is_authenticated', False):
        profile = UserProfile.objects.filter(user=user).only('phone_number').first()
        if profile and profile.phone_number.strip():
            available_channels.update({'phone', 'whatsapp'})
    if not available_channels:
        available_channels.add('portal')

    return [
        choice for choice in ProjectProposal.COMMUNICATION_CHANNEL_CHOICES
        if choice[0] in available_channels
    ]


def project_proposal_attachment_upload(instance, filename):
    return f'project-proposal-attachments/{instance.proposal_id}/{filename}'


class ProjectProposalAttachment(models.Model):
    proposal = models.ForeignKey(
        ProjectProposal,
        on_delete=models.CASCADE,
        related_name='attachments',
    )
    file = models.FileField(
        storage=private_storage,
        upload_to=project_proposal_attachment_upload,
        validators=[validate_portal_upload],
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)


class ProjectProgress(models.Model):
    PROGRESS_CHOICES = [
        ('received', 'Received'),
        ('in_progress', IN_PROGRESS_LABEL),
        ('review', 'Awaiting Review'),
        ('completed', 'Completed'),
    ]
    proposal = models.ForeignKey(ProjectProposal, on_delete=models.CASCADE, related_name='progress_updates')
    title = models.CharField(max_length=180)
    summary = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=PROGRESS_CHOICES, default='received')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.proposal.title} / {self.title}'


class ProjectComment(models.Model):
    proposal = models.ForeignKey(ProjectProposal, on_delete=models.CASCADE, related_name='comments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='proposal_comments')
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.user.username}: {self.message[:40]}'


class Announcement(models.Model):
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True)
    kind = models.CharField(
        max_length=40,
        default='Update',
        help_text='Use "Notice" for a message from the admin; other types appear under Advancements.',
    )
    attachment = models.FileField(upload_to='admin-media/advancements/', blank=True, validators=[validate_advancement_upload])
    display_seconds = models.PositiveIntegerField(default=6, help_text='Seconds before the next advancement is shown.')
    is_dismissible = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class DashboardAdvertisement(models.Model):
    title = models.CharField(max_length=160)
    body = models.TextField()
    audience_roles = models.JSONField(
        default=list,
        blank=True,
        help_text='Choose one or more user roles. Leave blank to target all non-admin roles.',
    )
    button_label = models.CharField(max_length=60, blank=True, default='')
    button_url = models.URLField(blank=True, default='')
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        allowed_roles = {
            role for role, _label in UserProfile.ROLE_CHOICES
            if role not in {'super_admin', 'assistant_admin'}
        }
        if not isinstance(self.audience_roles, list) or any(
            not isinstance(role, str) or role not in allowed_roles
            for role in self.audience_roles
        ):
            raise ValidationError({'audience_roles': 'Choose only valid non-admin user roles.'})
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'The end time must be later than the start time.'})
        if self.button_url and not self.button_label.strip():
            raise ValidationError({'button_label': 'Add a label when a button URL is set.'})

    def targets_role(self, role, now=None):
        now = now or timezone.now()
        return (
            self.is_published
            and (not self.starts_at or self.starts_at <= now)
            and (not self.ends_at or self.ends_at > now)
            and (not self.audience_roles or role in self.audience_roles)
        )

    @property
    def audience_role_labels(self):
        labels = dict(UserProfile.ROLE_CHOICES)
        return [labels[role] for role in self.audience_roles if role in labels]


class DashboardAdvertisementDismissal(models.Model):
    advertisement = models.ForeignKey(
        DashboardAdvertisement,
        on_delete=models.CASCADE,
        related_name='dismissals',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dashboard_ad_dismissals',
    )
    dismissed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['advertisement', 'user'],
                name='unique_dashboard_ad_dismissal',
            ),
        ]


class WorkDocument(models.Model):
    ACCESS_CHOICES = [('view_only', 'View and comment only'), ('download', 'Download after approval')]
    STATUS_CHOICES = [('active', 'Active'), ('archived', 'Archived')]
    PROGRESS_STATUS_CHOICES = [('assigned', 'Assigned'), ('in_progress', IN_PROGRESS_LABEL), ('review', 'Awaiting Review'), ('completed', 'Completed')]
    title = models.CharField(max_length=180)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='work_documents')
    proposal = models.ForeignKey(ProjectProposal, on_delete=models.SET_NULL, null=True, blank=True, related_name='work_documents')
    file = models.FileField(storage=private_storage, upload_to='work-documents/', validators=[validate_portal_upload])
    description = models.TextField(blank=True)
    access_level = models.CharField(max_length=20, choices=ACCESS_CHOICES, default='view_only')
    download_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_published = models.BooleanField(default=True)
    print_allowed = models.BooleanField(default=True)
    share_allowed = models.BooleanField(default=True)
    access_code_expiry_days = models.PositiveIntegerField(default=7)
    access_code_max_downloads = models.PositiveIntegerField(default=1)
    progress_percent = models.PositiveSmallIntegerField(
        default=0,
        validators=[MaxValueValidator(100)],
        help_text='Enter a completion percentage from 0 to 100. Completed work is automatically set to 100%.',
    )
    progress_status = models.CharField(max_length=20, choices=PROGRESS_STATUS_CHOICES, default='assigned')
    watermark_enabled = models.BooleanField(default=True, help_text='Show the user-specific watermark in the protected viewer.')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.title} / {self.owner.username}'

    @property
    def display_progress_percent(self):
        return 100 if self.progress_status == 'completed' else self.progress_percent

    @property
    def requires_paid_booking_download(self):
        if self.download_price is not None and self.download_price > 0:
            if self.proposal_id is None:
                return True
        if self.proposal_id is None:
            return False
        if self.proposal.price is not None and self.proposal.price > 0:
            return not self.proposal.payments.filter(status='paid').exists()
        return False

    def save(self, *args, **kwargs):
        if self.progress_status == 'completed':
            self.progress_percent = 100
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'progress_percent'}
        super().save(*args, **kwargs)


class DocumentComment(models.Model):
    document = models.ForeignKey(WorkDocument, on_delete=models.CASCADE, related_name='comments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class DocumentCommentReaction(models.Model):
    REACTION_CHOICES = [('like', 'Like'), ('dislike', 'Dislike')]
    comment = models.ForeignKey(DocumentComment, on_delete=models.CASCADE, related_name='reactions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reaction = models.CharField(max_length=8, choices=REACTION_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['comment', 'user'], name='unique_document_comment_reaction'),
        ]


class DownloadRequest(models.Model):
    STATUS_CHOICES = [
        ('payment_required', 'Payment required'),
        ('pending', 'Payment pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('failed', 'Payment failed'),
        ('cancelled', 'Payment cancelled'),
    ]
    DELIVERY_CHANNEL_CHOICES = [
        ('email', 'Email'),
        ('whatsapp', 'WhatsApp'),
        ('sms', 'SMS'),
        ('telegram', 'Telegram'),
    ]
    document = models.ForeignKey(WorkDocument, on_delete=models.CASCADE, related_name='download_requests')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='download_requests')
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='payment_required')
    reference = models.CharField(max_length=80, unique=True, default=make_download_reference)
    delivery_channel = models.CharField(max_length=20, choices=DELIVERY_CHANNEL_CHOICES, default='email')
    delivery_target = models.CharField(max_length=255, blank=True, default='')
    permissions = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class AccessCode(models.Model):
    document = models.ForeignKey(WorkDocument, on_delete=models.CASCADE, related_name='access_codes')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='document_access_codes')
    download_request = models.ForeignKey(DownloadRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='access_codes')
    payment = models.ForeignKey(
        Payment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='document_access_codes',
    )
    code = models.CharField(max_length=40, unique=True, default=make_access_code)
    expires_at = models.DateTimeField(null=True, blank=True)
    max_downloads = models.PositiveIntegerField(default=1)
    download_count = models.PositiveIntegerField(default=0)
    permissions = models.JSONField(default=list)
    print_allowed = models.BooleanField(default=True)
    share_allowed = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class DocumentDownload(models.Model):
    document = models.ForeignKey(WorkDocument, on_delete=models.CASCADE, related_name='downloads')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='document_downloads',
    )
    payment = models.ForeignKey(
        Payment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='document_downloads',
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    downloaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-downloaded_at']


class DocumentViewRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]
    document = models.ForeignKey(WorkDocument, on_delete=models.CASCADE, related_name='view_requests')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='document_view_requests')
    reason = models.TextField(blank=True, max_length=1000)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_document_view_requests',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True, max_length=1000)
    access_code = models.OneToOneField(
        AccessCode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='view_request',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['document', 'user'],
                condition=models.Q(status='pending'),
                name='unique_pending_document_view_request',
            ),
        ]


class VisitorMessage(models.Model):
    STATUS_CHOICES = [('new', 'New'), ('read', 'Read'), ('replied', 'Replied')]
    name = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='new')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name}: {self.message[:40]}'


class SiteSection(models.Model):
    SECTION_TYPES = [
        ('header', 'Header'),
        ('banner', 'Banner'),
        ('nav_bar', 'Navigation Bar'),
        ('left_sidebar', 'Left Sidebar'),
        ('center_content', 'Center Content'),
        ('right_sidebar', 'Right Sidebar'),
        ('footer', 'Footer'),
    ]

    slug = models.SlugField(max_length=120, unique=True)
    section_type = models.CharField(max_length=30, choices=SECTION_TYPES, default='center_content')
    title = models.CharField(max_length=180, blank=True)
    description = models.TextField(blank=True)
    image = models.FileField(upload_to='site-branding/', blank=True, validators=[validate_portal_image])
    content = models.TextField(blank=True, help_text='HTML content for this section. You can paste custom markup here.')
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'section_type', 'slug']
        verbose_name = 'Site section'
        verbose_name_plural = 'Site sections'

    def __str__(self):
        return f'{self.get_section_type_display()} / {self.slug}'


class NavigationLink(models.Model):
    KIND_CHOICES = [
        ('link', 'Navigation link'),
        ('phone', 'Phone number'),
        ('email', 'Email address'),
        ('map', 'Map link'),
    ]
    label = models.CharField(max_length=100)
    url = models.CharField(
        max_length=500,
        help_text='Use a same-page URL such as /#about to show content in the center panel.',
    )
    center_content = models.TextField(
        blank=True,
        help_text='Write an introduction, leave a blank line, then add one bullet point per line.',
    )
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='link')
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'label']

    def __str__(self):
        return self.label

    def clean(self):
        super().clean()
        parsed_url = urlparse((self.url or '').strip())
        is_local_url = not parsed_url.scheme and not parsed_url.netloc
        is_web_url = parsed_url.scheme in {'http', 'https'} and bool(parsed_url.netloc)
        is_contact_url = (
            self.kind == 'phone' and parsed_url.scheme == 'tel' and bool(parsed_url.path)
        ) or (
            self.kind == 'email' and parsed_url.scheme == 'mailto' and bool(parsed_url.path)
        )
        if not (is_local_url or is_web_url or is_contact_url):
            raise ValidationError({
                'url': 'Use a local path, an HTTP(S) URL, a tel: URL for phone links, or a mailto: URL for email links.',
            })
        is_center_link = (
            self.kind == 'link'
            and is_local_url
            and parsed_url.path in {'', '/'}
            and bool(parsed_url.fragment)
        )
        if is_center_link:
            try:
                validate_slug(parsed_url.fragment)
            except ValidationError as error:
                raise ValidationError({
                    'url': 'Use a simple section slug in same-page URLs, for example /#about.',
                }) from error
        if is_center_link and not self.center_content.strip():
            raise ValidationError({
                'center_content': 'Add the text to display in the center panel for this link.',
            })
        if self.center_content.strip() and not is_center_link:
            raise ValidationError({
                'center_content': 'Center panel content requires a same-page URL such as /#about.',
            })


class SocialLink(models.Model):
    platform = models.CharField(max_length=60, help_text='The label shown in the footer, for example Mastodon or Threads.')
    url = models.URLField()
    icon_class = models.CharField(max_length=60, default='bi-link-45deg', help_text='Bootstrap Icons class, for example bi-instagram.')
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'platform']

    def __str__(self):
        return self.platform

    def get_platform_display(self):
        display_names = {
            'x': 'X',
            'linkedin': 'LinkedIn',
            'youtube': 'YouTube',
            'tiktok': 'TikTok',
            'whatsapp': 'WhatsApp',
            'github': 'GitHub',
        }
        return display_names.get(self.platform.lower(), self.platform.title())


class StylePreference(models.Model):
    PART_CHOICES = SiteSection.SECTION_TYPES
    THEME_CHOICES = [(f'theme-{index}', f'Theme {index}') for index in range(1, 21)]
    part = models.CharField(max_length=30, choices=PART_CHOICES, unique=True)
    theme = models.CharField(max_length=20, choices=THEME_CHOICES, default='theme-1')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['part']

    def __str__(self):
        return f'{self.get_part_display()} / {self.get_theme_display()}'


class EmployerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='employer_profile')
    company_name = models.CharField(max_length=160)
    industry = models.CharField(max_length=120, blank=True)
    location = models.CharField(max_length=160, blank=True)
    website = models.URLField(blank=True)
    is_verified = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=False)
    is_suspended = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.company_name


class Job(models.Model):
    STATUS_CHOICES = [('draft', 'Draft'), ('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('suspended', 'Suspended'), ('expired', 'Expired'), ('closed', 'Closed')]
    WORKPLACE_CHOICES = [('remote', 'Remote'), ('onsite', 'On-site'), ('hybrid', 'Hybrid')]
    title = models.CharField(max_length=160)
    employer = models.ForeignKey(EmployerProfile, on_delete=models.CASCADE, related_name='jobs')
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='jobs')
    description = models.TextField()
    skills = models.CharField(max_length=400, blank=True)
    location = models.CharField(max_length=160, blank=True)
    workplace = models.CharField(max_length=20, choices=WORKPLACE_CHOICES, default='onsite')
    deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class JobApplication(models.Model):
    STATUS_CHOICES = [('applied', 'Applied'), ('review', 'Under Review'), ('shortlisted', 'Shortlisted'), ('interview', 'Interview'), ('selected', 'Selected'), ('rejected', 'Rejected')]
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='applications')
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='job_applications')
    cover_note = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='applied')
    is_flagged = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['job', 'applicant'], name='unique_job_applicant'),
        ]
        ordering = ['-created_at']


class WorkProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='work_profile')
    categories = models.ManyToManyField(Category, blank=True, related_name='work_profiles')
    headline = models.CharField(max_length=160, blank=True)
    bio = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username} work profile'


class PortfolioItem(models.Model):
    profile = models.ForeignKey(WorkProfile, on_delete=models.CASCADE, related_name='portfolio_items')
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    file = models.FileField(
        storage=private_storage,
        upload_to=work_sample_upload,
        blank=True,
        validators=[validate_portal_upload],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} / {self.profile.user.username}'


class Report(models.Model):
    STATUS_CHOICES = [('new', 'New'), ('investigating', 'Investigating'), ('action_taken', 'Action Taken'), ('resolved', 'Resolved'), ('closed', 'Closed')]
    KIND_CHOICES = [('user', 'User'), ('job', 'Job'), ('payment', 'Payment'), ('content', 'Content'), ('technical', 'Technical')]
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reports_made')
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    subject = models.CharField(max_length=180)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='new')
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_reports')
    resolution = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Event(models.Model):
    STATUS_CHOICES = [('draft', 'Draft'), ('pending', 'Pending'), ('published', 'Published'), ('cancelled', 'Cancelled'), ('completed', 'Completed')]
    DIRECTION_CHOICES = [('up', 'Up'), ('down', 'Down'), ('left', 'Left'), ('right', 'Right')]
    title = models.CharField(max_length=180)
    description = models.CharField(max_length=220)
    starts_at = models.DateTimeField()
    location = models.CharField(max_length=180, blank=True)
    is_online = models.BooleanField(default=False)
    display_direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, default='up')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    created_at = models.DateTimeField(auto_now_add=True)


class MediaAsset(models.Model):
    TYPE_CHOICES = [('video', 'Video'), ('audio', 'Audio'), ('document', 'Document'), ('flyer', 'Flyer'), ('image', 'Image'), ('livestream', 'Livestream')]
    STATUS_CHOICES = [('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('archived', 'Archived')]
    title = models.CharField(max_length=180)
    media_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    file = models.FileField(upload_to='admin-media/', blank=True, validators=[validate_portal_upload])
    external_url = models.URLField(blank=True)
    live_ends_at = models.DateTimeField(null=True, blank=True, help_text='Required for a livestream that should end automatically.')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def embed_url(self):
        if not self.external_url:
            return ''
        parsed = urlparse(self.external_url)
        host = parsed.netloc.lower().removeprefix('www.')
        if host == 'youtu.be':
            video_id = parsed.path.strip('/')
            return f'https://www.youtube.com/embed/{video_id}' if video_id else self.external_url
        if host in {'youtube.com', 'm.youtube.com'}:
            if parsed.path == '/watch':
                video_id = parse_qs(parsed.query).get('v', [''])[0]
                return f'https://www.youtube.com/embed/{video_id}' if video_id else self.external_url
            if parsed.path.startswith('/shorts/'):
                video_id = parsed.path.split('/shorts/', 1)[1].split('/', 1)[0]
                return f'https://www.youtube.com/embed/{video_id}' if video_id else self.external_url
            if parsed.path.startswith('/embed/'):
                return self.external_url
        return self.external_url


class SupportTicket(models.Model):
    CATEGORY_CHOICES = [
        ('complaint', 'Complaint'),
        ('payment', 'Payment'),
        ('download', 'Download'),
        ('view_access', 'View access'),
        ('revision', 'Revision'),
        ('general', 'General query'),
        ('support', 'Support'),
    ]
    PRIORITY_CHOICES = [('low', 'Low'), ('normal', 'Normal'), ('high', 'High'), ('urgent', 'Urgent')]
    STATUS_CHOICES = [('open', 'Open'), ('in_progress', IN_PROGRESS_LABEL), ('closed', 'Closed')]
    reference = models.CharField(max_length=48, unique=True, blank=True, default='', editable=False)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='support')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='support_tickets')
    subject = models.CharField(max_length=180)
    description = models.TextField()
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='normal')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_tickets')
    internal_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = make_categorized_support_ticket_reference(self.category)
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'reference'}
        super().save(*args, **kwargs)


class SupportReply(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name='replies')
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='support_replies',
    )
    message = models.TextField()
    is_staff_reply = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.ticket.reference} reply by {self.author.username}'


class Notification(models.Model):
    CHANNEL_CHOICES = [('web', 'Website'), ('email', 'Email'), ('sms', 'SMS'), ('push', 'Push')]
    title = models.CharField(max_length=180)
    body = models.TextField()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='notifications',
    )
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default='web')
    audience = models.CharField(max_length=80, default='all')
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='audit_events')
    action = models.CharField(max_length=180)
    object_type = models.CharField(max_length=80, blank=True)
    object_id = models.CharField(max_length=80, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    result = models.CharField(max_length=40, default='successful')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class BackupRecord(models.Model):
    STATUS_CHOICES = [('created', 'Created'), ('failed', 'Failed'), ('restored', 'Restored')]
    filename = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='created')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class SystemSetting(models.Model):
    key = models.CharField(
        max_length=100,
        unique=True,
        help_text='Use service_request_guest_copy, dashboard_message_prompt, or referral_commission_rate to configure portal behavior.',
    )
    value = models.TextField(
        blank=True,
        help_text='Setting value; referral_commission_rate is a percentage from 0 to 100.',
    )
    is_secret = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class APIIntegration(models.Model):
    name = models.CharField(max_length=120)
    provider = models.CharField(max_length=120)
    is_enabled = models.BooleanField(default=False)
    masked_credentials = models.CharField(max_length=255, blank=True)
    last_status = models.CharField(max_length=40, default='not checked')
    updated_at = models.DateTimeField(auto_now=True)


class ReferralLink(models.Model):
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='referral_link',
    )
    code = models.CharField(max_length=32, unique=True, default=make_referral_code)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.owner.get_username()} / {self.code}'


class ReferralClick(models.Model):
    referral_link = models.ForeignKey(
        ReferralLink,
        on_delete=models.CASCADE,
        related_name='clicks',
    )
    visitor_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['referral_link', 'visitor_hash'],
                name='unique_referral_click_per_visitor',
            ),
        ]


class ReferralAttribution(models.Model):
    referral_link = models.ForeignKey(
        ReferralLink,
        on_delete=models.PROTECT,
        related_name='attributions',
    )
    referred_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='referral_attribution',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    qualified_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.referral_link.owner.get_username()} referred {self.referred_user.get_username()}'


class AdvertisementCampaign(models.Model):
    PLATFORM_CHOICES = [
        ('facebook', 'Facebook'),
        ('instagram', 'Instagram'),
        ('tiktok', 'TikTok'),
        ('whatsapp', 'WhatsApp link sharing'),
        ('x', 'X'),
        ('telegram', 'Telegram'),
        ('other', 'Other'),
    ]
    STATUS_CHOICES = [
        ('pending_review', 'Pending review'),
        ('active', 'Active'),
        ('paused', 'Paused'),
        ('completed', 'Completed'),
        ('rejected', 'Rejected'),
    ]
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='advertisement_campaigns',
    )
    code = models.CharField(max_length=40, unique=True, default=make_campaign_code)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    platforms = models.JSONField(default=list, blank=True)
    commission_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    minimum_purchase = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending_review')
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(commission_rate__gte=0) & models.Q(commission_rate__lte=100),
                name='campaign_commission_rate_in_range',
            ),
        ]

    def clean(self):
        super().clean()
        allowed_platforms = {value for value, _label in self.PLATFORM_CHOICES}
        if not isinstance(self.platforms, list) or any(
            not isinstance(platform, str) or platform not in allowed_platforms
            for platform in self.platforms
        ):
            raise ValidationError({'platforms': 'Choose only supported campaign platforms.'})
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'The end time must be later than the start time.'})

    def is_live(self, now=None):
        now = now or timezone.now()
        return (
            self.status == 'active'
            and (not self.starts_at or self.starts_at <= now)
            and (not self.ends_at or self.ends_at > now)
        )

    def __str__(self):
        return f'{self.name} / {self.owner.get_username()}'


class CampaignVisit(models.Model):
    campaign = models.ForeignKey(
        AdvertisementCampaign,
        on_delete=models.CASCADE,
        related_name='visits',
    )
    visitor_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['campaign', 'visitor_hash'],
                name='unique_campaign_visit_per_visitor',
            ),
        ]


class CampaignAttribution(models.Model):
    campaign = models.ForeignKey(
        AdvertisementCampaign,
        on_delete=models.PROTECT,
        related_name='attributions',
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='campaign_attribution',
    )
    created_at = models.DateTimeField(auto_now_add=True)


class CampaignProofSubmission(models.Model):
    PUBLIC_PLATFORM_CHOICES = [
        ('facebook', 'Facebook'),
        ('instagram', 'Instagram'),
        ('tiktok', 'TikTok'),
        ('x', 'X'),
        ('telegram', 'Telegram'),
        ('other', 'Other'),
    ]
    STATUS_CHOICES = [
        ('pending', 'Awaiting verification'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
    ]
    campaign = models.ForeignKey(
        AdvertisementCampaign,
        on_delete=models.CASCADE,
        related_name='proof_submissions',
    )
    platform = models.CharField(max_length=20, choices=PUBLIC_PLATFORM_CHOICES)
    post_url = models.URLField(max_length=500, unique=True)
    evidence_notes = models.TextField(blank=True, max_length=2000)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_campaign_proofs',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.campaign.name} / {self.get_platform_display()} / {self.get_status_display()}'


class ReferralCommission(models.Model):
    STATUS_CHOICES = [('earned', 'Earned'), ('reversed', 'Reversed')]
    referral = models.ForeignKey(
        ReferralAttribution,
        on_delete=models.PROTECT,
        related_name='commissions',
    )
    payment = models.OneToOneField(
        Payment,
        on_delete=models.PROTECT,
        related_name='referral_commission',
    )
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='earned')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def clean(self):
        if self.payment_id and self.referral_id:
            if self.payment.user_id != self.referral.referred_user_id:
                raise ValidationError('Commission payment must belong to the referred user.')
            if self.referral.referral_link.owner_id == self.referral.referred_user_id:
                raise ValidationError('A user cannot earn a commission from their own payment.')

    def __str__(self):
        return f'{self.referral.referral_link.owner.get_username()} / {self.payment.reference} / KES {self.amount}'


class CampaignCommission(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending review'),
        ('approved', 'Approved'),
        ('reversed', 'Reversed'),
    ]
    campaign = models.ForeignKey(
        AdvertisementCampaign,
        on_delete=models.PROTECT,
        related_name='commissions',
    )
    payment = models.OneToOneField(
        Payment,
        on_delete=models.PROTECT,
        related_name='campaign_commission',
    )
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def clean(self):
        if self.payment_id and self.campaign_id:
            attribution = getattr(self.payment.user, 'campaign_attribution', None)
            if attribution is None or attribution.campaign_id != self.campaign_id:
                raise ValidationError('Campaign commission payment must belong to an attributed customer.')
            if not self.campaign.proof_submissions.filter(status='verified').exists():
                raise ValidationError('A verified social post is required for campaign commission.')

    def __str__(self):
        return f'{self.campaign.name} / {self.payment.reference} / KES {self.amount}'


class CommissionWithdrawal(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('paid', 'Paid'),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='commission_withdrawals',
    )
    reference = models.CharField(max_length=40, unique=True, default=make_withdrawal_reference)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_commission_withdrawals',
    )
    review_note = models.CharField(max_length=1000, blank=True)
    payout_reference = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.reference} / {self.user.get_username()} / KES {self.amount}'
