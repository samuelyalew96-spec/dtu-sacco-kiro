# notifications/services.py
"""SMS gateway integration with console/mock fallback for offline development."""
from __future__ import annotations

import json
from urllib import request

from django.conf import settings


def send_sms_alert(member, event_type, message):
    """Send an SMS alert and always persist a NotificationLog outcome."""
    from notifications.models import NotificationLog

    phone_number = getattr(member, 'phone_number', '') or ''
    log_status = NotificationLog.Status.FAILED
    gateway_url = getattr(settings, 'SMS_GATEWAY_URL', '') or ''
    api_key = getattr(settings, 'SMS_API_KEY', '') or ''

    if gateway_url:
        try:
            payload = json.dumps({
                'to': phone_number,
                'message': message,
                'event_type': event_type,
            }).encode('utf-8')
            req = request.Request(
                gateway_url,
                data=payload,
                headers={
                    'Content-Type': 'application/json',
                    'Authorization': f'Bearer {api_key}',
                },
                method='POST',
            )
            with request.urlopen(req, timeout=5) as response:
                if 200 <= response.status < 300:
                    log_status = NotificationLog.Status.SENT
        except Exception:
            log_status = NotificationLog.Status.FAILED
    elif getattr(settings, 'DEBUG', False) or not gateway_url:
        print(f'[SMS:{event_type}] {phone_number}: {message}')
        log_status = NotificationLog.Status.SENT

    return NotificationLog.objects.create(
        recipient_member=member,
        phone_number=phone_number,
        message=message,
        event_type=event_type,
        status=log_status,
    )
