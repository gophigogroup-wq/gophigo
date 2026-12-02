import hashlib
import hmac
import json
import os
import uuid
import requests
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, HotelRoom, Product, PromoCode, Purchase
from notifications import send_purchase_receipt_email
from security import get_signed_cookie
from sms_service import send_purchase_sms

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _normalize_tz_phone(phone: str) -> str:
    clean = (phone or "").strip().replace(" ", "").replace("+", "")
    if clean.startswith("0") and len(clean) == 10:
        return "255" + clean[1:]
    return clean


def calculate_zero_custody_split(category: str, amount: float) -> tuple[float, float]:
    """
    Returns (partner_share, gophigo_fee) based on category rules:
    - Hotel & Ticket (including Bus Tickets): 95% Partner / 5% Gophigo
    - Books, Newspapers/Magazines, Media (Video & Music), University Manuals, Law, Religious: 50% Partner / 50% Gophigo
    """
    cat = (category or "").strip().lower()
    if cat in ["hotel", "ticket", "busticket", "bus"]:
        gophigo_rate = 0.05
    else:
        gophigo_rate = 0.50

    gophigo_fee = round(amount * gophigo_rate, 2)
    partner_share = round(amount - gophigo_fee, 2)
    return partner_share, gophigo_fee


def _disburse_partner_share_via_snippe(partner_phone: str, partner_name: str, amount: float, reference: str) -> tuple[bool, str]:
    """Triggers immediate pass-through disbursement to partner wallet on payment confirmation."""
    api_key = os.environ.get("SNIPPE_API_KEY")
    if not api_key or not partner_phone or amount <= 0:
        return False, "Missing API key, partner phone, or zero amount"

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    parts = (partner_name or "Gophigo Partner").strip().split(" ", 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else "Partner"

    payload = {
        "amount": int(round(amount)),
        "currency": "TZS",
        "recipient": {
            "phone_number": _normalize_tz_phone(partner_phone),
            "firstname": first_name,
            "lastname": last_name,
        },
        "narration": f"Gophigo Instant Settlement ({reference[:10]})",
        "metadata": {"purchase_reference": reference},
    }

    try:
        res = requests.post("https://api.snippe.sh/v1/payouts", json=payload, headers=headers, timeout=15)
        if res.status_code in [200, 201]:
            data = res.json()
            payout_ref = data.get("data", {}).get("reference") or f"PAYOUT-{reference[:10]}"
            return True, payout_ref
        return False, res.text
    except Exception as e:
        return False, str(e)


def _payment_waiting_html(navbar: str, footer: str, amount: float, phone: str, purchase_ref: str) -> str:
    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Confirm Payment — Gophigo</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
        {navbar}
        <div style="padding:45px 15px;">
            <div style="background:white; max-width:440px; margin:auto; padding:32px 24px; border-radius:12px; text-align:center; box-shadow:0 4px 16px rgba(0,0,0,0.08);">
                <div style="font-size:44px; margin-bottom:10px;">📲</div>
                <h2 style="color:#2ecc71; margin:0 0 10px;">Payment Prompt Sent!</h2>
                <p style="color:#2c3e50; font-size:15px; line-height:1.5;">
                    We sent a mobile money request of <strong>{amount:,.0f} TZS</strong> to <strong>{phone}</strong>.
                </p>
                <p style="color:#555; font-size:13.5px;">
                    Check your phone and enter your M-Pesa / Tigo Pesa / Airtel Money PIN to unlock instantly.
                </p>
                <div id="statusBanner" style="background:#fff8e1; color:#7f6000; padding:10px; border-radius:6px; font-size:13px; font-weight:bold; margin:16px 0;">
                    ⏳ Waiting for mobile money confirmation...
                </div>
                <p style="color:#95a5a6; font-size:12px;">Ref: {purchase_ref}</p>
                <a href="/my-library" style="display:inline-block; margin-top:12px; background:#3498db; color:white; padding:12px 24px; text-decoration:none; border-radius:6px; font-weight:bold;">
                    Go to My Library
                </a>
            </div>
        </div>
        <script>
            const ref = "{purchase_ref}";
            const timer = setInterval(async () => {{
                try {{
                    const res = await fetch("/api/payment-status/" + ref);
                    const data = await res.json();
                    if (data.status === "paid") {{
                        clearInterval(timer);
                        const banner = document.getElementById("statusBanner");
                        banner.style.background = "#d4edda";
                        banner.style.color = "#155724";
                        banner.innerText = "✅ Payment Confirmed! Opening your library...";
                        setTimeout(() => {{ window.location.href = "/my-library"; }}, 1200);
                    }} else if (data.status === "failed") {{
                        clearInterval(timer);
                        const banner = document.getElementById("statusBanner");
                        banner.style.background = "#f8d7da";
                        banner.style.color = "#721c24";
                        banner.innerText = "❌ Payment was cancelled or failed. Please try again.";
                    }}
                }} catch (err) {{}}
            }}, 3000);
        </script>
        {footer}
    </body>
    </html>
    """


@router.get("/api/payment-status/{reference}")
def check_payment_status(reference: str):
    with Session(engine) as session:
        purchase = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
        if not purchase:
            return JSONResponse({"status": "not_found"}, status_code=404)
        return JSONResponse({"status": purchase.status})


@router.post("/pay-product/{product_id}")
def process_payment_product(
    request: Request,
    product_id: int,
    phone: str = Form(...),
    supporter_tier: str = Form("Standard"),
    custom_vip_amount: float = Form(None),
    promo_code: str = Form(""),
):
    get_navbar, FOOTER = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url=f"/customer-login?next=/checkout-product/{product_id}", status_code=303)

    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        p = session.get(Product, product_id)

        if not p or not c:
            return HTMLResponse(
                content=f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Product or customer account not found.</h2>{FOOTER}",
                status_code=400,
            )

        base_price = float(p.price or 0)
        if supporter_tier == "Super VIP":
            final_amount = max(10000.0, float(custom_vip_amount or 10000.0), base_price)
        elif supporter_tier == "Executive Producer":
            final_amount = base_price * 5.0
        elif supporter_tier == "VIP Supporter":
            final_amount = base_price * 2.0
        else:
            final_amount = base_price

        clean_promo = promo_code.strip().upper()
        if clean_promo:
            promo = session.exec(select(PromoCode).where(PromoCode.code == clean_promo)).first()
            if (
                promo
                and promo.is_active
                and promo.author_id == p.author_id
                and promo.used_count < promo.max_uses
                and (not promo.product_id or promo.product_id == p.id)
            ):
                final_amount = round(final_amount * (1.0 - (promo.discount_percent / 100.0)), 2)
                promo.used_count += 1
                session.add(promo)

        partner_share, gophigo_fee = calculate_zero_custody_split(p.category, final_amount)

        purchase_ref = str(uuid.uuid4())

        # Affiliate commission tracking
        ref_cookie = request.cookies.get("gophigo_ref")
        referrer_id = int(ref_cookie) if (ref_cookie and ref_cookie.isdigit() and int(ref_cookie) != c.id) else None
        commission = round(final_amount * 0.10, 2) if referrer_id else 0.0

        purchase = Purchase(
            customer_id=c.id,
            author_id=p.author_id,
            book_title=p.title,
            pdf_file=p.file_url,
            format_bought=p.category,
            phone_number=phone.strip(),
            reference=purchase_ref,
            amount_paid=final_amount,
            gophigo_fee=gophigo_fee,
            partner_share=partner_share,
            supporter_tier=supporter_tier,
            referrer_id=referrer_id,
            referral_commission=commission,
            status="pending",
        )
        session.add(purchase)
        session.commit()

        api_key = os.environ.get("SNIPPE_API_KEY")
        if not api_key:
            return HTMLResponse(
                content=f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Payment gateway configuration missing. Contact support.</h2>{FOOTER}",
                status_code=500,
            )

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        name_parts = c.fullname.split(" ", 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else "Customer"
        clean_phone = _normalize_tz_phone(phone)

        payload = {
            "phone_number": clean_phone,
            "webhook_url": "https://www.gophigo.co.tz/snippe-webhook",
            "customer": {"firstname": first_name, "lastname": last_name, "email": c.email},
            "business_name": "Gophigo Store",
            "details": {
                "amount": int(final_amount),
                "currency": "TZS",
                "description": f"Gophigo ({supporter_tier}): {p.title}",
            },
            "metadata": {
                "purchase_reference": purchase_ref,
                "partner_share": partner_share,
                "gophigo_fee": gophigo_fee,
            },
        }

        try:
            response = requests.post("https://api.snippe.sh/v1/payments", json=payload, headers=headers, timeout=15)
            if response.status_code in [200, 201]:
                data = response.json()
                snippe_ref = data.get("data", {}).get("reference")
                if snippe_ref:
                    purchase.snippe_ref = snippe_ref
                    session.add(purchase)
                    session.commit()

                payment_url = data.get("data", {}).get("checkout_url") or data.get("data", {}).get("payment_url")
                if payment_url:
                    return RedirectResponse(url=payment_url, status_code=303)

                return HTMLResponse(
                    content=_payment_waiting_html(get_navbar(request), FOOTER, final_amount, phone, purchase_ref),
                    status_code=200,
                )

            purchase.status = "failed"
            session.add(purchase)
            session.commit()
            return
