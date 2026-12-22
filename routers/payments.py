import os
import uuid
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Product, Purchase

router = APIRouter()

SNIPPE_BASE_URL = "https://api.snippe.sh/v1"


def _normalize_tz_phone(raw_phone: str) -> str:
    digits = "".join(ch for ch in (raw_phone or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        return "255" + digits[1:]
    if digits.startswith("255") and len(digits) == 12:
        return digits
    if len(digits) == 9:
        return "255" + digits
    return digits


def _send_snippe_disbursement(
    snippe_key: str,
    payout_method: str,
    payout_account: str,
    recipient_name: str,
    amount: float,
    narration: str,
    idempotency_key: str,
) -> tuple[bool, str]:
    method_clean = (payout_method or "Mobile Money").strip().lower()
    norm_phone = _normalize_tz_phone(payout_account)

    if "lipa" in method_clean or "till" in method_clean:
        channel = "lipa_namba"
        destination = (payout_account or "").strip()
    elif "bank" in method_clean or "benki" in method_clean:
        channel = "bank"
        destination = (payout_account or "").strip()
    else:
        channel = "mobile"
        destination = norm_phone if len(norm_phone) == 12 else (payout_account or "").strip()

    payload = {
        "amount": int(round(amount)),
        "currency": "TZS",
        "channel": channel,
        "recipient_phone": norm_phone if channel == "mobile" else destination,
        "recipient_account": destination,
        "recipient_name": recipient_name or "Gophigo Partner",
        "narration": narration[:60],
        "idempotency_key": idempotency_key,
    }
    try:
        resp = httpx.post(
            f"{SNIPPE_BASE_URL}/payouts/send",
            json=payload,
            headers={
                "Authorization": f"Bearer {snippe_key}",
                "Content-Type": "application/json",
            },
            timeout=20.0,
        )
        print(
            f"[SNIPPE PAYOUT] method={payout_method} channel={channel} "
            f"dest={destination} amt={int(round(amount))} status={resp.status_code} body={resp.text[:300]}"
        )
        if resp.status_code in (200, 201):
            data = resp.json() if resp.text else {}
            d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
            tx_ref = str(d_obj.get("reference") or d_obj.get("id") or "DISBURSED_OK")
            return True, tx_ref
        return False, f"HTTP_{resp.status_code}:{resp.text[:140]}"
    except Exception as exc:
        print(f"[SNIPPE PAYOUT ERR] {exc}")
        return False, f"ERR:{exc}"


@router.post("/payments/webhook")
async def snippe_payments_webhook(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "Invalid JSON"}, status_code=400)

    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    raw_status = str(
        payload.get("status")
        or data.get("status")
        or payload.get("event")
        or payload.get("type")
        or ""
    ).strip().lower()

    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    purchase_ref = str(
        metadata.get("purchase_reference")
        or metadata.get("reference")
        or ""
    ).strip()
    ext_ref = str(data.get("external_reference") or "").strip()
    snippe_ref = str(data.get("reference") or "").strip()

    if not any(k in raw_status for k in ("paid", "completed", "success", "succeeded")):
        return JSONResponse({"ok": True, "ignored_status": raw_status})

    snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()

    with Session(engine) as session:
        purchase = None
        for candidate in (purchase_ref, ext_ref, snippe_ref):
            if candidate:
                purchase = session.exec(
                    select(Purchase).where(Purchase.reference == candidate)
                ).first()
                if purchase:
                    break

        if not purchase:
            return JSONResponse(
                {
                    "ok": False,
                    "error": "Purchase not found",
                    "purchase_ref": purchase_ref,
                    "ext_ref": ext_ref,
                },
                status_code=404,
            )

        already_paid = str(purchase.status or "").lower() == "paid"
        already_sent = str(getattr(purchase, "payout_status", "") or "").startswith("sent")
        if already_paid and already_sent:
            return JSONResponse({"ok": True, "message": "Already settled", "ref": purchase.reference})

        paid_amt = float(purchase.amount_paid or 0.0)
        gophigo_fee = round(paid_amt * 0.10, 2)
        partner_share = round(max(0.0, paid_amt - gophigo_fee), 2)

        purchase.status = "paid"
        purchase.gophigo_fee = gophigo_fee
        purchase.partner_share = partner_share

        author = session.get(Author, purchase.author_id) if purchase.author_id else None
        product = None
        prod_id = getattr(purchase, "product_id", None)
        if prod_id:
            product = session.get(Product, prod_id)

        payout_method = (
            (getattr(product, "payout_method", None) if product else None)
            or (getattr(author, "payout_method", None) if author else None)
            or "Mobile Money"
        ).strip()

        payout_account = (
            (getattr(product, "payout_account", None) if product else None)
            or (getattr(author, "payout_account", None) if author else None)
            or (getattr(author, "phone_number", None) if author else None)
            or ""
        ).strip()

        payout_name = (
            (getattr(product, "payout_account_name", None) if product else None)
            or (getattr(author, "payout_account_name", None) if author else None)
            or (getattr(author, "fullname", None) if author else None)
            or "Partner"
        ).strip()

        if snippe_key and partner_share > 0 and payout_account:
            ok, out_ref = _send_snippe_disbursement(
                snippe_key=snippe_key,
                payout_method=payout_method,
                payout_account=payout_account,
                recipient_name=payout_name,
                amount=partner_share,
                narration=f"Gophigo Payout {purchase.reference}",
                idempotency_key=f"PAYOUT-{purchase.reference}-{uuid.uuid4().hex[:6]}",
            )
            if ok:
                purchase.payout_status = f"sent:{out_ref}"
                purchase.payout_ref = out_ref
            else:
                purchase.payout_status = f"failed:{out_ref[:60]}"
        else:
            purchase.payout_status = "missing_recipient_account"

        session.add(purchase)
        session.commit()

        return JSONResponse({
            "ok": True,
            "reference": purchase.reference,
            "amount_paid": paid_amt,
            "partner_share": partner_share,
            "gophigo_fee": gophigo_fee,
            "payout_method": payout_method,
            "recipient_used": payout_account or "NONE",
            "payout_status": purchase.payout_status,
        })
