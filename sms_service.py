import os
import requests


def _format_tz_msisdn(phone: str) -> str:
    clean = "".join(ch for ch in (phone or "").strip() if ch.isdigit())
    if clean.startswith("0") and len(clean) == 10:
        return "255" + clean[1:]
    if len(clean) == 9 and clean[0] in ("6", "7"):
        return "255" + clean
    return clean


def send_gophigo_sms(phone_number: str, message: str) -> bool:
    """Send a transactional SMS via Tanzanian SMS gateway (NextSMS / Beem / Briq compatible).
    Fails safely without blocking payment webhooks if env vars are not set.
    """
    api_url = os.environ.get("SMS_API_URL", "").strip()
    api_key = os.environ.get("SMS_API_KEY", "").strip()
    sender_id = os.environ.get("SMS_SENDER_ID", "GOPHIGO").strip()

    msisdn = _format_tz_msisdn(phone_number)
    if not (api_url and api_key and msisdn and message):
        return False

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "from": sender_id,
        "to": msisdn,
        "text": message,
        "message": message,
        "source_addr": sender_id,
        "dest_addr": msisdn,
    }

    try:
        res = requests.post(api_url, json=payload, headers=headers, timeout=10)
        return res.status_code in (200, 201, 202)
    except Exception as exc:
        print(f"[Gophigo SMS Warning] Could not send to {msisdn}: {exc}")
        return False


def send_purchase_sms(
    phone_number: str,
    customer_name: str,
    item_title: str,
    category: str,
    amount_paid: float,
    reference: str,
) -> bool:
    first_name = (customer_name or "Mteja").split()[0]
    if category == "Ticket":
        action_hint = "Fungua QR Ticket yako: gophigo.co.tz/my-library"
    elif category == "Hotel":
        action_hint = "Booking imethibitishwa: gophigo.co.tz/my-library"
    else:
        action_hint = "Pakua/Soma sasa: gophigo.co.tz/my-library"

    sms_text = (
        f"Ahsante {first_name}! Malipo ya {amount_paid:,.0f} TZS ({item_title}) yamepokelewa. "
        f"Ref: {reference}. {action_hint}"
    )
    return send_gophigo_sms(phone_number, sms_text)
