import base64
import json
import re
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare


class DarajaError(Exception):
    pass


class DarajaRejected(DarajaError):
    pass


def daraja_is_configured():
    callback_token = settings.MPESA_CALLBACK_TOKEN
    callback_base = urlparse(settings.MPESA_CALLBACK_BASE_URL)
    return (
        settings.MPESA_ENVIRONMENT in {'sandbox', 'production'}
        and bool(settings.MPESA_CONSUMER_KEY)
        and bool(settings.MPESA_CONSUMER_SECRET)
        and bool(settings.MPESA_SHORTCODE)
        and bool(settings.MPESA_PASSKEY)
        and callback_base.scheme == 'https'
        and bool(callback_base.netloc)
        and not callback_base.username
        and not callback_base.password
        and callback_base.path in {'', '/'}
        and not callback_base.query
        and not callback_base.fragment
        and settings.MPESA_TIMEOUT_SECONDS > 0
        and re.fullmatch(r'[A-Za-z0-9_-]{32,128}', callback_token) is not None
    )


def callback_token_matches(token):
    expected = settings.MPESA_CALLBACK_TOKEN
    return bool(expected) and constant_time_compare(token, expected)


def normalize_phone_number(value):
    digits = re.sub(r'\D', '', str(value or ''))
    if digits.startswith('0'):
        digits = f'254{digits[1:]}'
    elif digits.startswith('7') or digits.startswith('1'):
        digits = f'254{digits}'
    if not re.fullmatch(r'254(?:7|1)\d{8}', digits):
        raise ValueError('Enter a valid Kenyan mobile number, such as 07XXXXXXXX or +2547XXXXXXXX.')
    return digits


def _api_base_url():
    if settings.MPESA_ENVIRONMENT == 'sandbox':
        return 'https://sandbox.safaricom.co.ke'
    if settings.MPESA_ENVIRONMENT == 'production':
        return 'https://api.safaricom.co.ke'
    raise DarajaError('MPESA_ENVIRONMENT must be sandbox or production.')


def _request_json(path, *, access_token=None, payload=None):
    headers = {'Accept': 'application/json'}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    if access_token:
        headers['Authorization'] = f'Bearer {access_token}'
    request = Request(f'{_api_base_url()}{path}', data=body, headers=headers)
    try:
        with urlopen(request, timeout=settings.MPESA_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode('utf-8'))
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        raise DarajaError('Safaricom could not be reached. The payment remains pending; check its status before retrying.') from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DarajaError('Safaricom returned an unreadable response. The payment remains pending.') from error
    if not isinstance(result, dict):
        raise DarajaError('Safaricom returned an invalid response.')
    return result


def _access_token():
    if not daraja_is_configured():
        raise DarajaError('M-Pesa is not configured. Contact the administrator or use the available manual payment option.')
    credentials = f'{settings.MPESA_CONSUMER_KEY}:{settings.MPESA_CONSUMER_SECRET}'.encode('utf-8')
    authorization = base64.b64encode(credentials).decode('ascii')
    request = Request(
        f'{_api_base_url()}/oauth/v1/generate?grant_type=client_credentials',
        headers={'Accept': 'application/json', 'Authorization': f'Basic {authorization}'},
    )
    try:
        with urlopen(request, timeout=settings.MPESA_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode('utf-8'))
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        raise DarajaError('Safaricom authentication is unavailable. The payment remains pending.') from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DarajaError('Safaricom authentication returned an unreadable response.') from error
    if not isinstance(result, dict) or not result.get('access_token'):
        raise DarajaError('Safaricom did not provide an access token.')
    return result['access_token']


def _timestamp_and_password():
    timestamp = timezone.localtime().strftime('%Y%m%d%H%M%S')
    password_source = f'{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{timestamp}'.encode('utf-8')
    password = base64.b64encode(password_source).decode('ascii')
    return timestamp, password


def callback_url():
    if not daraja_is_configured():
        raise DarajaError('M-Pesa is not configured with a public HTTPS callback URL.')
    callback_path = reverse('mpesa_callback', kwargs={'token': settings.MPESA_CALLBACK_TOKEN})
    return urljoin(f'{settings.MPESA_CALLBACK_BASE_URL}/', callback_path.lstrip('/'))


def initiate_stk_push(payment, phone_number):
    if payment.status != 'pending':
        raise DarajaError('Only pending payments can start an M-Pesa checkout.')
    if payment.checkout_request_id or payment.mpesa_request_started_at:
        raise DarajaError('An M-Pesa checkout is already pending for this payment.')
    if payment.amount <= 0 or payment.amount != payment.amount.to_integral_value():
        raise DarajaError('M-Pesa requires a positive whole-number amount in Kenyan shillings.')
    phone = normalize_phone_number(phone_number)
    access_token = _access_token()
    timestamp, password = _timestamp_and_password()
    payment.mpesa_phone_number = phone
    payment.mpesa_request_started_at = timezone.now()
    payment.save(update_fields=['mpesa_phone_number', 'mpesa_request_started_at'])
    payload = {
        'BusinessShortCode': settings.MPESA_SHORTCODE,
        'Password': password,
        'Timestamp': timestamp,
        'TransactionType': 'CustomerPayBillOnline',
        'Amount': int(payment.amount),
        'PartyA': phone,
        'PartyB': settings.MPESA_SHORTCODE,
        'PhoneNumber': phone,
        'CallBackURL': callback_url(),
        'AccountReference': payment.reference.replace('-', '')[:12],
        'TransactionDesc': 'LSDT project payment',
    }
    result = _request_json(
        '/mpesa/stkpush/v1/processrequest',
        access_token=access_token,
        payload=payload,
    )
    if str(result.get('ResponseCode', '')) != '0':
        description = str(result.get('ResponseDescription') or result.get('errorMessage') or 'Safaricom rejected the STK request.')
        try:
            payment.result_code = int(result.get('ResponseCode'))
        except (TypeError, ValueError):
            payment.result_code = None
        payment.status = 'failed'
        payment.result_description = description[:255]
        payment.save(update_fields=['status', 'result_code', 'result_description'])
        raise DarajaRejected(description[:255])
    checkout_request_id = result.get('CheckoutRequestID')
    merchant_request_id = result.get('MerchantRequestID')
    if not checkout_request_id or not merchant_request_id:
        raise DarajaError('Safaricom accepted the request but did not return transaction identifiers.')
    payment.checkout_request_id = str(checkout_request_id)
    payment.merchant_request_id = str(merchant_request_id)
    payment.result_description = str(result.get('CustomerMessage') or result.get('ResponseDescription') or '')[:255]
    payment.save(update_fields=[
        'checkout_request_id',
        'merchant_request_id',
        'mpesa_phone_number',
        'result_description',
    ])
    return result


def query_stk_push(payment):
    if not payment.checkout_request_id:
        raise DarajaError('This payment has no M-Pesa checkout to reconcile.')
    access_token = _access_token()
    timestamp, password = _timestamp_and_password()
    return _request_json(
        '/mpesa/stkpushquery/v1/query',
        access_token=access_token,
        payload={
            'BusinessShortCode': settings.MPESA_SHORTCODE,
            'Password': password,
            'Timestamp': timestamp,
            'CheckoutRequestID': payment.checkout_request_id,
        },
    )


def parse_callback(payload):
    try:
        callback = payload['Body']['stkCallback']
        checkout_request_id = callback['CheckoutRequestID']
        merchant_request_id = callback['MerchantRequestID']
        result_code = int(callback['ResultCode'])
    except (KeyError, TypeError, ValueError) as error:
        raise DarajaError('Safaricom sent an incomplete payment callback.') from error
    metadata = {}
    for item in callback.get('CallbackMetadata', {}).get('Item', []):
        if isinstance(item, dict) and 'Name' in item:
            metadata[item['Name']] = item.get('Value')
    amount_value = metadata.get('Amount')
    try:
        amount = Decimal(str(amount_value)) if amount_value is not None else None
    except (InvalidOperation, TypeError, ValueError) as error:
        raise DarajaError('Safaricom callback contains an invalid amount.') from error
    return {
        'checkout_request_id': str(checkout_request_id),
        'merchant_request_id': str(merchant_request_id),
        'result_code': result_code,
        'result_description': str(callback.get('ResultDesc') or '')[:255],
        'amount': amount,
        'receipt_number': str(metadata.get('MpesaReceiptNumber') or ''),
        'phone_number': str(metadata.get('PhoneNumber') or ''),
    }
