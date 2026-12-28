import base64
import hashlib
import hmac
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache


CODE_TTL_SECONDS = 600
RESEND_COOLDOWN_SECONDS = 60
MAX_CODE_ATTEMPTS = 5
MAX_IP_SENDS = 5
IP_SEND_WINDOW_SECONDS = 3600


class RegistrationOTPError(Exception):
    pass


def _twilio_configuration():
    account_sid = settings.TWILIO_ACCOUNT_SID
    auth_token = settings.TWILIO_AUTH_TOKEN
    messaging_service_sid = settings.TWILIO_MESSAGING_SERVICE_SID
    from_number = settings.TWILIO_FROM_NUMBER
    if not account_sid or not auth_token or bool(messaging_service_sid) == bool(from_number):
        raise RegistrationOTPError(
            'Phone verification is temporarily unavailable. Please try again later or contact support.'
        )
    return account_sid, auth_token, messaging_service_sid, from_number


def _cache_key(prefix, value):
    return f'registration-otp:{prefix}:{value}'


def _ip_key(remote_address):
    address_hash = hashlib.sha256((remote_address or 'unknown').encode()).hexdigest()
    return _cache_key('ip-sends', address_hash)


def _code_digest(user_id, code):
    value = f'{user_id}:{code}'.encode()
    return hmac.new(settings.SECRET_KEY.encode(), value, hashlib.sha256).hexdigest()


def ensure_registration_sms_available(remote_address):
    _twilio_configuration()
    if cache.get(_ip_key(remote_address), 0) >= MAX_IP_SENDS:
        raise RegistrationOTPError('Too many verification messages were requested. Please try again later.')


def _reserve_ip_send(ip_key):
    if cache.add(ip_key, 1, IP_SEND_WINDOW_SECONDS):
        return
    try:
        sends = cache.incr(ip_key)
    except ValueError:
        if cache.add(ip_key, 1, IP_SEND_WINDOW_SECONDS):
            return
        sends = cache.incr(ip_key)
    if sends > MAX_IP_SENDS:
        raise RegistrationOTPError('Too many verification messages were requested. Please try again later.')


def _send_twilio_sms(phone_number, message):
    account_sid, auth_token, messaging_service_sid, from_number = _twilio_configuration()
    fields = {'To': phone_number, 'Body': message}
    if messaging_service_sid:
        fields['MessagingServiceSid'] = messaging_service_sid
    else:
        fields['From'] = from_number

    url = f'https://api.twilio.com/2010-04-01/Accounts/{quote(account_sid, safe="")}/Messages.json'
    authorization = base64.b64encode(f'{account_sid}:{auth_token}'.encode()).decode('ascii')
    request = Request(
        url,
        data=urlencode(fields).encode(),
        headers={
            'Authorization': f'Basic {authorization}',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        method='POST',
    )
    try:
        with urlopen(request, timeout=settings.TWILIO_TIMEOUT_SECONDS) as response:
            if response.status not in {200, 201}:
                raise RegistrationOTPError(
                    'The SMS provider could not accept your verification message. Please try again shortly.'
                )
    except HTTPError as error:
        raise RegistrationOTPError(
            'The SMS provider could not accept your verification message. Please try again shortly.'
        ) from error
    except (URLError, OSError) as error:
        raise RegistrationOTPError(
            'The SMS provider could not be reached. Please try again shortly.'
        ) from error


def issue_registration_code(user_id, phone_number, remote_address):
    _twilio_configuration()

    ip_key = _ip_key(remote_address)
    cooldown_key = _cache_key('resend', user_id)
    if not cache.add(
        cooldown_key,
        time.time() + RESEND_COOLDOWN_SECONDS,
        RESEND_COOLDOWN_SECONDS,
    ):
        raise RegistrationOTPError('Please wait before requesting another verification code.')
    try:
        _reserve_ip_send(ip_key)
    except RegistrationOTPError:
        cache.delete(cooldown_key)
        raise

    code = f'{secrets.randbelow(10000):04d}'
    code_key = _cache_key('code', user_id)
    attempts_key = _cache_key('attempts', user_id)
    cache.set(code_key, _code_digest(user_id, code), CODE_TTL_SECONDS)
    cache.set(attempts_key, 0, CODE_TTL_SECONDS)

    try:
        _send_twilio_sms(
            phone_number,
            f'Your LSDT registration verification code is {code}. It expires in 10 minutes.',
        )
    except RegistrationOTPError:
        cache.delete(code_key)
        cache.delete(attempts_key)
        raise


def registration_code_state(user_id):
    return {
        'code_sent': cache.get(_cache_key('code', user_id)) is not None,
        'attempts_remaining': max(
            0,
            MAX_CODE_ATTEMPTS - cache.get(_cache_key('attempts', user_id), 0),
        ),
        'resend_seconds': max(
            0,
            int(cache.get(_cache_key('resend', user_id), 0) - time.time()),
        ),
    }


def verify_registration_code(user_id, code):
    code_key = _cache_key('code', user_id)
    attempts_key = _cache_key('attempts', user_id)
    attempts = cache.get(attempts_key, 0)
    if attempts >= MAX_CODE_ATTEMPTS:
        return 'locked'

    expected = cache.get(code_key)
    if expected is None:
        return 'expired'
    if hmac.compare_digest(_code_digest(user_id, code), expected):
        clear_registration_code(user_id)
        return 'verified'

    attempts += 1
    cache.set(attempts_key, attempts, CODE_TTL_SECONDS)
    return 'locked' if attempts >= MAX_CODE_ATTEMPTS else 'invalid'


def clear_registration_code(user_id):
    cache.delete_many([
        _cache_key('code', user_id),
        _cache_key('attempts', user_id),
        _cache_key('resend', user_id),
    ])
