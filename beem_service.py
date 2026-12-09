import asyncio
import os
import logging
import requests

logger = logging.getLogger(__name__)

BEEM_API_KEY = os.environ.get("BEEM_API_KEY", "")
BEEM_SECRET_KEY = os.environ.get("BEEM_SECRET_KEY", "")
BEEM_SENDER_ID = os.environ.get("BEEM_SENDER_ID", "GOPHIGO")


def normalize_tz_phone(phone: str) -> str:
    """Ensure phone number is in 2557XXXXXXXX format without '+'."""
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        return "255" + digits[1:]
    if digits.startswith("255") and len(digits) == 12:
        return digits
    return digits


def _send_beem_sms_sync(phone_number: str, message: str) -> bool:
    if not BEEM_API_KEY or not BEEM_SECRET_KEY:
        logger.warning("BEEM_API_KEY or BEEM_SECRET_KEY missing; skipping SMS.")
        return False

    msisdn = normalize_tz_phone(phone_number)
    payload = {
        "source_addr": BEEM_SENDER_ID,
        "schedule_time": "",
        "encoding": 0,
        "message": message,
        "recipients": [{"recipient_id": 1, "dest_addr": msisdn}],
    }

    try:
        resp = requests.post(
            "https://apisms.beem.africa/v1/send",
            json=payload,
            auth=(BEEM_API_KEY, BEEM_SECRET_KEY),
            timeout=15,
        )
        data = resp.json()
        if resp.status_code == 200 and data.get("successful"):
            return True
        logger.error(f"Beem SMS failed ({resp.status_code}): {data}")
        return False
    except Exception as exc:
        logger.exception(f"Beem SMS exception: {exc}")
        return False


async def send_beem_sms(phone_number: str, message: str) -> bool:
    """Send a single SMS via Beem Africa v1 REST API without blocking FastAPI."""
    return await asyncio.to_thread(_send_beem_sms_sync, phone_number, message)
