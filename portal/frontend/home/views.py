import json
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib.parse import urlparse

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ...dashboard_context import dashboard_template_context
from ...permissions import is_full_admin
from ...models import (
    Announcement,
    Category,
    DigitalListing,
    DeviceListing,
    HomePageTraffic,
    NavigationLink,
    Payment,
    Project,
    RepairService,
    Service,
    SiteSection,
    available_project_deliverables,
    available_contact_channel_choices,
)


def _homepage_device_type(user_agent):
    user_agent = user_agent.lower()
    if (
        any(token in user_agent for token in ('ipad', 'tablet', 'kindle', 'silk/'))
        or ('android' in user_agent and 'mobile' not in user_agent)
        or ('macintosh' in user_agent and 'mobile/' in user_agent)
    ):
        return 'tablet'
    if any(token in user_agent for token in ('mobi', 'iphone', 'ipod', 'android')):
        return 'mobile'
    if any(token in user_agent for token in ('windows', 'macintosh', 'linux', 'x11', 'cros')):
        return 'desktop'
    return 'other'


def _record_homepage_traffic(request):
    today = timezone.localdate()
    device_type = _homepage_device_type(request.META.get('HTTP_USER_AGENT', ''))
    is_unique_daily_session = request.session.get('_homepage_traffic_date') != today.isoformat()

    with transaction.atomic():
        traffic, _ = HomePageTraffic.objects.get_or_create(
            date=today,
            device_type=device_type,
        )
        increments = {'page_views': F('page_views') + 1}
        if is_unique_daily_session:
            increments['unique_daily_sessions'] = F('unique_daily_sessions') + 1
        HomePageTraffic.objects.filter(pk=traffic.pk).update(**increments)

    if is_unique_daily_session:
        request.session['_homepage_traffic_date'] = today.isoformat()


def _format_navigation_section(link, section_id):
    content = link.center_content.replace('\r\n', '\n').replace('\r', '\n')
    lines = content.split('\n')
    separator = next((index for index, line in enumerate(lines) if not line.strip()), None)
    description_lines = lines if separator is None else lines[:separator]
    bullet_lines = [] if separator is None else lines[separator + 1:]
    bullet_points = [
        line.strip()[2:].strip()
        if line.strip().startswith(('• ', '- ', '* '))
        else line.strip()
        for line in bullet_lines
        if line.strip()
    ]
    return {
        'section_id': section_id,
        'link': link,
        'description': '\n'.join(description_lines).strip(),
        'bullet_points': bullet_points,
    }


def _catalogue_page_urls(request, page, parameter):
    urls = {}
    page_numbers = {
        'previous': page.previous_page_number() if page.has_previous() else None,
        'next': page.next_page_number() if page.has_next() else None,
    }
    for direction, page_number in page_numbers.items():
        if page_number is None:
            continue
        query_params = request.GET.copy()
        query_params[parameter] = page_number
        urls[direction] = f'?{query_params.urlencode()}'
    return urls


def _positive_id(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value if 0 < value < 2 ** 63 else None


def home(request):
    selected_service_id = _positive_id(request.GET.get('service'))
    selected_category_id = _positive_id(request.GET.get('category'))
    query = request.GET.get('q', '').strip()[:100]
    all_services = Service.objects.select_related('category')
    selected_service = (
        all_services.filter(pk=selected_service_id).first()
        if selected_service_id
        else None
    )
    categories = Category.objects.all()
    if query:
        category_filter = (
            Q(name__icontains=query)
            | Q(services__title__icontains=query)
            | Q(services__subtitle__icontains=query)
        )
        if selected_category_id:
            category_filter |= Q(pk=selected_category_id)
        categories = categories.filter(category_filter).distinct()
    category = (
        Category.objects.filter(pk=selected_category_id).first()
        if selected_category_id
        else None
    )

    services = all_services
    if category:
        services = services.filter(category=category)
    if query:
        services = services.filter(Q(title__icontains=query) | Q(subtitle__icontains=query))
    category_services = category.services.all() if category else Service.objects.none()
    selected_service_services = (
        selected_service.category.services.all()
        if selected_service
        else Service.objects.none()
    )
    if query:
        service_filter = Q(title__icontains=query) | Q(subtitle__icontains=query)
        category_services = category_services.filter(service_filter)
        if selected_service:
            selected_service_services = selected_service_services.filter(
                service_filter | Q(pk=selected_service.pk)
            )
    site_sections = SiteSection.objects.filter(is_active=True).order_by('sort_order', 'section_type', 'slug')
    section_map = {section.section_type: section for section in site_sections}
    navigation_links = list(NavigationLink.objects.filter(is_active=True))
    navigation_sections = {}
    for link in navigation_links:
        if link.kind != 'link':
            continue
        parsed_url = urlparse(link.url.strip())
        if parsed_url.scheme or parsed_url.netloc or parsed_url.path not in {'', '/', request.path} or not parsed_url.fragment:
            continue
        navigation_sections.setdefault(
            parsed_url.fragment,
            _format_navigation_section(link, parsed_url.fragment),
        )
    device_page = Paginator(
        DeviceListing.objects.filter(is_published=True),
        18,
    ).get_page(request.GET.get('devices_page'))
    repair_page = Paginator(
        RepairService.objects.filter(is_published=True),
        18,
    ).get_page(request.GET.get('repairs_page'))
    product_page = Paginator(
        DigitalListing.objects.filter(is_published=True),
        18,
    ).get_page(request.GET.get('products_page'))
    response = render(request, 'home.html', {
        'categories': categories,
        'services': services,
        'selected_service': selected_service,
        'selected_category': category,
        'selected_category_services': category_services,
        'selected_service_services': selected_service_services,
        'communication_channel_choices': available_contact_channel_choices(request.user),
        'query': query,
        'navigation_links': navigation_links,
        'navigation_sections': navigation_sections.values(),
        'projects': available_project_deliverables(limit=6),
        'announcements': Announcement.objects.all()[:4],
        'device_listings': device_page,
        'device_page': device_page,
        'device_page_urls': _catalogue_page_urls(request, device_page, 'devices_page'),
        'repair_services': repair_page,
        'repair_page': repair_page,
        'repair_page_urls': _catalogue_page_urls(request, repair_page, 'repairs_page'),
        'digital_listings': product_page,
        'product_page': product_page,
        'product_page_urls': _catalogue_page_urls(request, product_page, 'products_page'),
        'header_section': section_map.get('header'),
        'banner_section': section_map.get('banner'),
        'navbar_section': section_map.get('nav_bar'),
        'left_sidebar_section': section_map.get('left_sidebar'),
        'center_content_section': section_map.get('center_content'),
        'right_sidebar_section': section_map.get('right_sidebar'),
        'footer_section': section_map.get('footer'),
    })
    _record_homepage_traffic(request)
    return response


@require_POST
def company_assistant_request(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Send a valid JSON request.'}, status=400)

    assistant_type = str(payload.get('type', '')).strip().lower()
    goal = str(payload.get('goal', '')).strip()
    audience = str(payload.get('audience', '')).strip()
    needs = str(payload.get('needs', '')).strip()

    workflow = {
        'software': 'Device and laptop sales',
        'ai': 'Computer and device repairs',
        'digital-support': 'Digital products and technical support',
    }.get(assistant_type)
    if not workflow:
        return JsonResponse({'error': 'Choose a valid LSDT service area.'}, status=400)
    if not goal or len(goal) > 400:
        return JsonResponse({'error': 'Describe the project goal in 400 characters or fewer.'}, status=400)
    if len(audience) > 160 or len(needs) > 400:
        return JsonResponse({'error': 'Audience and needs must fit the allowed limits.'}, status=400)

    ip_address = request.META.get('REMOTE_ADDR', 'unknown')
    rate_key = f"lsdt-assistant:{ip_address}"
    request_count = cache.get(rate_key, 0)
    if request_count >= 10:
        return JsonResponse({'error': 'Too many assistant requests. Please try again later.'}, status=429)
    cache.set(rate_key, request_count + 1, 900)

    api_key = getattr(settings, 'OPENAI_API_KEY', '')
    if not api_key:
        return JsonResponse({
            'error': 'The LSDT AI assistant is not configured yet.',
            'configuration_required': True,
        }, status=503)

    system_prompt = (
        "You are the official project assistant for LEINA SOFTWARE DEVELOPMENT TECHNOLOGY (LSDT). "
        "Only help with LSDT device and laptop sales, computer repair services, digital products, and technical support. "
        "Do not present yourself as a general-purpose assistant, do not discuss other companies, and do not invent "
        "pricing, delivery dates, partnerships, certifications, or account details. Give a concise, practical response "
        "organized into: Recommended LSDT scope, Requirements to confirm, and Next action. Ask for clarification only "
        "when it is necessary for the stated service area."
    )
    user_prompt = (
        f"Service area: {workflow}\n"
        f"Project goal: {goal}\n"
        f"Intended users: {audience or 'Not provided'}\n"
        f"Needs: {needs or 'Not provided'}"
    )
    api_payload = {
        'model': getattr(settings, 'OPENAI_MODEL', 'gpt-4o-mini'),
        'temperature': 0.2,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
    }
    api_request = urllib_request.Request(
        f"{getattr(settings, 'OPENAI_API_BASE', 'https://api.openai.com/v1').rstrip('/')}/chat/completions",
        data=json.dumps(api_payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib_request.urlopen(api_request, timeout=30) as response:
            result = json.loads(response.read().decode('utf-8'))
    except urllib_error.HTTPError as exc:
        exc.read()
        return JsonResponse({
            'error': 'The LSDT AI assistant could not complete the request.',
            'provider_status': exc.code,
        }, status=502)
    except urllib_error.URLError:
        return JsonResponse({'error': 'The LSDT AI service is temporarily unavailable.'}, status=503)

    answer = (
        result.get('choices', [{}])[0]
        .get('message', {})
        .get('content', '')
        .strip()
    )
    if not answer:
        return JsonResponse({'error': 'The assistant returned an empty response.'}, status=502)
    return JsonResponse({'answer': answer})


def service_detail(request, pk):
    context = dashboard_template_context(request.user)
    context['service'] = get_object_or_404(Service, pk=pk)
    return render(request, 'service_detail.html', context)


def project_detail(request, pk):
    project = get_object_or_404(Project, pk=pk)
    project_admin = is_full_admin(request.user)
    if (not project.has_download_file or not project.download_ready) and not project_admin:
        messages.info(request, 'This project is not available until the administrator marks its deliverable complete.')
        return redirect('dashboard' if request.user.is_authenticated else 'home')
    payment = Payment.objects.filter(user=request.user, project=project).first() if request.user.is_authenticated else None
    has_paid = bool(payment and payment.status == 'paid' and payment.access_code)
    has_verified_code = bool(payment and payment.code_verified_at)
    context = dashboard_template_context(request.user, active_section='project-payments')
    context.update({
        'project': project,
        'project_admin': project_admin,
        'has_paid': has_paid,
        'has_verified_code': has_verified_code,
        'payment_confirmed': bool(payment and payment.status == 'paid'),
        'has_download_file': project.has_download_file,
        'download_ready': project.download_ready,
        'payment': payment,
    })
    return render(request, 'project_detail.html', context)
