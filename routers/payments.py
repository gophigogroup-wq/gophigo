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
    from fastpai import LipaPolepoleInstallment
    with Session(engine) as session:
        if reference.startswith("LPP-PAY-"):
            inst = session.exec(select(LipaPolepoleInstallment).where(LipaPolepoleInstallment.reference == reference)).first()
            if not inst:
                return JSONResponse({"status": "not_found"}, status_code=404)
            return JSONResponse({"status": inst.status})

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
                    inst.reference = snippe_ref
                    session.add(inst)
                    session.commit()
                    installment_ref = snippe_ref
                    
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
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Payment Request Rejected</h2><p>{response.text}</p><a href='/checkout-product/{product_id}'>Try Again</a></div>{FOOTER}",
                status_code=400,
            )

        except Exception as e:
            purchase.status = "failed"
            session.add(purchase)
            session.commit()
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Gateway Timeout</h2><p>{str(e)}</p><a href='/checkout-product/{product_id}'>Try Again</a></div>{FOOTER}",
                status_code=500,
            )


@router.get("/shipping-address/{author_id}", response_class=HTMLResponse)
def shipping_address_form(request: Request, author_id: int):
    get_navbar, FOOTER = _shared_ui()
    return (
        '<html><body style="font-family:Arial; background:#f4f4f4;">'
        + get_navbar(request)
        + f'<div style="padding:50px;"><div style="background:white; padding:30px; border-radius:8px; max-width:400px; margin:auto;"><h2>Shipping Details</h2><p>Where should we deliver your paperback?</p><form action="/calculate-shipping/{author_id}" method="POST"><label>Phone Number:</label><br><input type="text" name="phone" required style="width:100%; padding:10px; margin:10px 0;"><br><label>Region / City:</label><br><input type="text" name="region" required style="width:100%; padding:10px; margin:10px 0;"><br><label>Delivery Address:</label><br><textarea name="address" required style="width:100%; padding:10px; margin:10px 0;"></textarea><br><button type="submit" style="background:#2ecc71; color:white; padding:12px; border:none; width:100%; border-radius:5px;">Complete Order</button></form></div></div>'
        + FOOTER
        + "</body></html>"
    )


@router.post("/calculate-shipping/{author_id}", response_class=HTMLResponse)
def calculate_shipping(
    request: Request,
    author_id: int,
    phone: str = Form(...),
    region: str = Form(...),
    address: str = Form(...),
):
    get_navbar, FOOTER = _shared_ui()
    with Session(engine) as session:
        a = session.get(Author, author_id)
        book_price = a.paperback_price
        shipping_fee = 15000.0
        total_price = book_price + shipping_fee

        return f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="background:white; padding:40px; border-radius:8px; max-width:400px; margin:auto;"><h2 style="text-align:center; color:#2c3e50;">Order Summary</h2><img src="{a.cover_image}" style="width:100px; height:150px; object-fit:contain; display:block; margin:0 auto 20px;"><div style="display:flex; justify-content:space-between; margin-bottom:10px;"><span>Book Price:</span><strong>{book_price:,.0f} TZS</strong></div><div style="display:flex; justify-content:space-between; margin-bottom:10px;"><span>Delivery Fee:</span><strong>{shipping_fee:,.0f} TZS</strong></div><hr><div style="display:flex; justify-content:space-between; margin-bottom:20px; font-size:20px; color:#2ecc71;"><span>Total:</span><strong>{total_price:,.0f} TZS</strong></div><form action="/confirm-paperback/{author_id}" method="POST"><input type="hidden" name="phone" value="{phone}"><input type="hidden" name="region" value="{region}"><input type="hidden" name="address" value="{address}"><button type="submit" style="background:#3498db; color:white; padding:15px; border:none; width:100%; border-radius:5px; font-size:16px; font-weight:bold; cursor:pointer;">Confirm &amp; Pay {total_price:,.0f} TZS</button></form></div></div>{FOOTER}</body></html>'


@router.post("/confirm-paperback/{author_id}", response_class=HTMLResponse)
def confirm_paperback(
    request: Request,
    author_id: int,
    phone: str = Form(...),
    region: str = Form(...),
    address: str = Form(...),
):
    get_navbar, FOOTER = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login", status_code=303)

    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        a = session.get(Author, author_id)
        if not c or not a:
            return HTMLResponse(content="<h1>Invalid order request.</h1>", status_code=400)

        existing = session.exec(
            select(Purchase).where(
                Purchase.customer_id == c.id,
                Purchase.author_id == a.id,
                Purchase.format_bought == "Paperback",
            )
        ).first()
        if not existing:
            order_ref = str(uuid.uuid4())
            total_amt = float(a.paperback_price or 0) + 15000.0
            partner_share, gophigo_fee = calculate_zero_custody_split("Book", float(a.paperback_price or 0))
            session.add(
                Purchase(
                    customer_id=c.id,
                    author_id=a.id,
                    book_title=a.book_title,
                    format_bought="Paperback",
                    phone_number=phone,
                    region=region,
                    shipping_address=address,
                    reference=order_ref,
                    amount_paid=total_amt,
                    gophigo_fee=gophigo_fee,
                    partner_share=partner_share,
                    status="paid",
                )
            )
            session.commit()

            try:
                send_purchase_receipt_email(
                    to_email=c.email,
                    customer_name=c.fullname,
                    item_title=a.book_title,
                    category="Paperback Print Edition",
                    amount_paid=total_amt,
                    reference=order_ref[:12].upper(),
                    extra_details=f"Delivery Address: {address}, {region} (Tel: {phone})",
                )
            except Exception:
                pass

    return f"<html><body style='font-family:Arial; background:#f4f4f4;'>{get_navbar(request)}<div style='text-align:center; padding:100px;'><h1 style='color:#2ecc71;'>Order Successful!</h1><p>Your paperback is being prepared for printing.</p><p>We will deliver it to: {address}, {region}.</p><a href='/' style='background:#3498db; color:white; padding:12px 25px; text-decoration:none; border-radius:5px;'>Continue Shopping</a></div>{FOOTER}</body></html>"

@router.post("/snippe-webhook")
async def snippe_webhook(request: Request):
    raw_body = await request.body()

    webhook_secret = os.environ.get("SNIPPE_WEBHOOK_SECRET")
    if webhook_secret:
        sig_header = request.headers.get("X-Snippe-Signature") or request.headers.get("X-Webhook-Signature") or ""
        expected = hmac.new(webhook_secret.encode(), raw_body, hashlib.sha256).hexdigest()
        if sig_header and not hmac.compare_digest(sig_header.replace("sha256=", ""), expected):
            return JSONResponse({"status": "error", "message": "invalid signature"}, status_code=401)

    try:
        event = json.loads(raw_body)
    except Exception:
        return JSONResponse({"status": "error", "message": "invalid json"}, status_code=400)

    event_type = str(event.get("type") or event.get("event") or "").lower()
    data = event.get("data", {}) or {}
    payment_status = str(data.get("status") or event.get("status") or "").lower()

    metadata = data.get("metadata", {}) or {}
    purchase_ref = metadata.get("purchase_reference")
    snippe_ref_from_payload = data.get("reference")

    if not purchase_ref and not snippe_ref_from_payload:
        return JSONResponse({"status": "ignored", "message": "no reference"}, status_code=200)

    is_success = (
        "completed" in event_type
        or "success" in event_type
        or payment_status in ["paid", "completed", "success", "successful"]
    )
    is_failed = (
        "failed" in event_type
        or "cancelled" in event_type
        or payment_status in ["failed", "cancelled", "expired", "rejected"]
    )

    with Session(engine) as session:
        # 1. Kagua kwanza kama ni malipo ya awamu ya LipaPolepole (LPP-PAY-...)
        from fastpai import LipaPolepoleEvent, LipaPolepoleInstallment, LipaPolepolePlan

        lpp_inst = None
        if purchase_ref and str(purchase_ref).startswith("LPP-PAY-"):
            lpp_inst = session.exec(
                select(LipaPolepoleInstallment).where(LipaPolepoleInstallment.reference == purchase_ref)
            ).first()
        if not lpp_inst and snippe_ref_from_payload:
            lpp_inst = session.exec(
                select(LipaPolepoleInstallment).where(LipaPolepoleInstallment.reference == snippe_ref_from_payload)
            ).first()

        if lpp_inst:
            import random
            from datetime import datetime, timezone

            if is_success and lpp_inst.status != "paid":
                lpp_inst.status = "paid"
                session.add(lpp_inst)

                plan = session.get(LipaPolepolePlan, lpp_inst.plan_id)
                if plan:
                    plan.amount_paid = round(float(plan.amount_paid) + float(lpp_inst.amount), 2)
                    plan.updated_at = datetime.now(timezone.utc)
                    if plan.amount_paid >= plan.target_amount:
                        plan.status = "completed"
                        if not plan.ticket_code:
                            plan.ticket_code = f"VIP-{random.randint(100000, 999999)}"
                    session.add(plan)

                    lpp_event = session.get(LipaPolepoleEvent, plan.event_id)
                    organizer = session.get(Author, lpp_event.organizer_id) if lpp_event else None
                    if organizer and organizer.phone and float(lpp_inst.organizer_share or 0) > 0:
                        _disburse_partner_share_via_snippe(
                            partner_phone=organizer.phone,
                            partner_name=organizer.fullname,
                            amount=float(lpp_inst.organizer_share),
                            reference=lpp_inst.reference,
                        )

                    session.commit()

                    if plan.phone_number:
                        rem = max(0.0, plan.target_amount - plan.amount_paid)
                        status_note = f"TIKETI: {plan.ticket_code}" if plan.ticket_code else f"Baki: TZS {rem:,.0f}"
                        try:
                            send_purchase_sms(
                                phone_number=plan.phone_number,
                                customer_name=plan.customer_name,
                                item_title=f"{lpp_event.title if lpp_event else 'LipaPolepole'} ({plan.plan_code} | {status_note})",
                                category="LipaPolepole",
                                amount_paid=float(lpp_inst.amount),
                                reference=lpp_inst.reference[-10:],
                            )
                        except Exception:
                            pass
            elif is_failed and lpp_inst.status == "pending":
                lpp_inst.status = "failed"
                session.add(lpp_inst)
                session.commit()

            return JSONResponse({"status": "success"}, status_code=200)
        # 2. Vinginevyo, ni manunuzi ya kawaida (Book, Media, Hotel, Ticket)
        purchase = session.exec(
            select(Purchase).where(
                (Purchase.reference == purchase_ref) | (Purchase.snippe_ref == snippe_ref_from_payload)
            )
        ).first()

        if not purchase:
            return JSONResponse({"status": "not_found"}, status_code=200)

        if is_success and purchase.status != "paid":
            purchase.status = "paid"

            if not getattr(purchase, "partner_share", 0):
                p_share, g_fee = calculate_zero_custody_split(purchase.format_bought, float(purchase.amount_paid or 0))
                purchase.partner_share = p_share
                purchase.gophigo_fee = g_fee

            partner = session.get(Author, purchase.author_id)
            if partner and partner.phone and float(purchase.partner_share or 0) > 0:
                disbursed, payout_info = _disburse_partner_share_via_snippe(
                    partner_phone=partner.phone,
                    partner_name=partner.fullname,
                    amount=float(purchase.partner_share),
                    reference=purchase.reference,
                )
                if disbursed:
                    purchase.payout_status = "disbursed"
                    purchase.payout_ref = payout_info
                else:
                    purchase.payout_status = "queued"

            session.add(purchase)

            booked_room = None
            if purchase.room_id:
                booked_room = session.get(HotelRoom, purchase.room_id)
                if booked_room:
                    booked_room.available_rooms = max(
                        0, booked_room.available_rooms - (purchase.rooms_booked or 1)
                    )
                    session.add(booked_room)

            session.commit()

            customer = session.get(Customer, purchase.customer_id)
            category_label = purchase.format_bought or "Digital Item"
            short_ref = (purchase.reference or purchase.snippe_ref or "CONFIRMED")[:12].upper()

            if customer and customer.email:
                if category_label == "Hotel":
                    room_label = booked_room.room_type if booked_room else "Standard Room"
                    extra = (
                        f"Room: {room_label} ({purchase.rooms_booked or 1} room(s)) • "
                        f"Check-in: {purchase.check_in_date or 'Confirmed'} • "
                        f"Stay: {purchase.nights or 1} night(s)"
                    )
                elif category_label == "Ticket":
                    extra = "Your entry QR Code ticket is active in My Library for gate scanning."
                else:
                    tier_note = f" ({purchase.supporter_tier})" if purchase.supporter_tier and purchase.supporter_tier != "Standard" else ""
                    extra = f"Tier: {purchase.supporter_tier or 'Standard'}{tier_note} • Ready to read/stream in My Library."

                try:
                    send_purchase_receipt_email(
                        to_email=customer.email,
                        customer_name=customer.fullname,
                        item_title=purchase.book_title,
                        category=category_label,
                        amount_paid=float(purchase.amount_paid or 0.0),
                        reference=short_ref,
                        extra_details=extra,
                    )
                except Exception:
                    pass

            if purchase.phone_number:
                try:
                    send_purchase_sms(
                        phone_number=purchase.phone_number,
                        customer_name=customer.fullname if customer else "Mteja",
                        item_title=purchase.book_title,
                        category=category_label,
                        amount_paid=float(purchase.amount_paid or 0.0),
                        reference=short_ref[:10],
                    )
                except Exception:
                    pass

        elif is_failed and purchase.status == "pending":
            purchase.status = "failed"
            session.add(purchase)
            session.commit()

    return JSONResponse({"status": "success"}, status_code=200)

@router.post("/payments/lipapolepole-checkout", response_class=HTMLResponse)
def lipapolepole_checkout(
    request: Request,
    plan_code: str = Form(...),
    amount: float = Form(...),
):
    get_navbar, FOOTER = _shared_ui()
    from fastpai import LipaPolepoleEvent, LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        plan = session.exec(
            select(LipaPolepolePlan).where(LipaPolepolePlan.plan_code == plan_code.strip().upper())
        ).first()
        if not plan:
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Mpango wa LipaPolepole haukupatikana.</h2>{FOOTER}",
                status_code=404,
            )

        event = session.get(LipaPolepoleEvent, plan.event_id)
        balance = max(0.0, float(plan.target_amount) - float(plan.amount_paid))
        if balance <= 0:
            return RedirectResponse(url=f"/lipapolepole/plan/{plan.plan_code}", status_code=303)

        pay_amount = round(min(float(amount), balance), 2)
        if pay_amount < 1000:
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Kiwango cha chini cha awamu ni TZS 1,000.</h2>{FOOTER}",
                status_code=400,
            )

        organizer_share, gophigo_fee = calculate_zero_custody_split("Ticket", pay_amount)
        installment_ref = f"LPP-PAY-{uuid.uuid4().hex[:12].upper()}"

        inst = LipaPolepoleInstallment(
            plan_id=plan.id,
            reference=installment_ref,
            amount=pay_amount,
            gophigo_fee=gophigo_fee,
            organizer_share=organizer_share,
            channel="WEB",
            status="pending",
        )
        session.add(inst)
        session.commit()

        api_key = os.environ.get("SNIPPE_API_KEY")
        if not api_key:
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Payment gateway configuration missing.</h2>{FOOTER}",
                status_code=500,
            )

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        name_parts = (plan.customer_name or "Gophigo Customer").strip().split(" ", 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else "Customer"
        clean_phone = _normalize_tz_phone(plan.phone_number)
        event_title = event.title if event else "LipaPolepole Plan"

        payload = {
            "phone_number": clean_phone,
            "webhook_url": "https://www.gophigo.co.tz/snippe-webhook",
            "customer": {
                "firstname": first_name,
                "lastname": last_name,
                "email": "lipapolepole@gophigo.co.tz",
            },
            "business_name": "Gophigo Store",
            "details": {
                "amount": int(round(pay_amount)),
                "currency": "TZS",
                "description": f"LipaPolepole ({plan.plan_code}): {event_title}",
            },
            "metadata": {
                "purchase_reference": installment_ref,
                "plan_code": plan.plan_code,
                "partner_share": organizer_share,
                "gophigo_fee": gophigo_fee,
            },
        }

        try:
            response = requests.post("https://api.snippe.sh/v1/payments", json=payload, headers=headers, timeout=15)
            if response.status_code in [200, 201]:
                data = response.json()
                payment_url = data.get("data", {}).get("checkout_url") or data.get("data", {}).get("payment_url")
                if payment_url:
                    return RedirectResponse(url=payment_url, status_code=303)

                return HTMLResponse(
                    content=f"""
                    <html>
                    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>LipaPolepole Payment</title></head>
                    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                        {get_navbar(request)}
                        <div style="padding:45px 15px;">
                            <div style="background:white; max-width:440px; margin:auto; padding:32px 24px; border-radius:12px; text-align:center; box-shadow:0 4px 16px rgba(0,0,0,0.08);">
                                <div style="font-size:44px; margin-bottom:10px;">📲</div>
                                <h2 style="color:#2ecc71; margin:0 0 10px;">Ombi la Malipo Limetumwa!</h2>
                                <p style="color:#2c3e50; font-size:15px;">Tumetuma ombi la <strong>TZS {pay_amount:,.0f}</strong> kwenye namba <strong>{plan.phone_number}</strong> kwa ajili ya mpango <strong>{plan.plan_code}</strong>.</p>
                                <div id="statusBanner" style="background:#fff8e1; color:#7f6000; padding:10px; border-radius:6px; font-size:13px; font-weight:bold; margin:16px 0;">
                                    ⏳ Inasubiri uthibitisho wa malipo kwenye simu yako...
                                </div>
                                <a href="/lipapolepole/plan/{plan.plan_code}" style="display:inline-block; margin-top:12px; background:#3498db; color:white; padding:12px 24px; text-decoration:none; border-radius:6px; font-weight:bold;">
                                    Rudi Kwenye Mpango Wangu
                                </a>
                            </div>
                        </div>
                        <script>
                            const ref = "{installment_ref}";
                            const timer = setInterval(async () => {{
                                try {{
                                    const res = await fetch("/api/payment-status/" + ref);
                                    const data = await res.json();
                                    if (data.status === "paid") {{
                                        clearInterval(timer);
                                        const banner = document.getElementById("statusBanner");
                                        banner.style.background = "#d4edda";
                                        banner.style.color = "#155724";
                                        banner.innerText = "✅ Awamu Imepokelewa! Inafungua maendeleo yako...";
                                        setTimeout(() => {{ window.location.href = "/lipapolepole/plan/{plan.plan_code}"; }}, 1200);
                                    }} else if (data.status === "failed") {{
                                        clearInterval(timer);
                                        const banner = document.getElementById("statusBanner");
                                        banner.style.background = "#f8d7da";
                                        banner.style.color = "#721c24";
                                        banner.innerText = "❌ Malipo yamesitishwa au kushindikana.";
                                    }}
                                }} catch (err) {{}}
                            }}, 3000);
                        </script>
                        {FOOTER}
                    </body>
                    </html>
                    """,
                    status_code=200,
                )

            inst.status = "failed"
            session.add(inst)
            session.commit()
            return HTMLResponse(
                f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Ombi Limekataliwa</h2><p>{response.text}</p><a href='/lipapolepole/plan/{plan.plan_code}'>Jaribu Tena</a></div>{FOOTER}",
                status_code=400,
            )
        except Exception as e:
            inst.status = "failed"
            session.add(inst)
            session.commit()
            return HTMLResponse(
                f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Hitilafu ya Mtandao</h2><p>{str(e)}</p><a href='/lipapolepole/plan/{plan.plan_code}'>Jaribu Tena</a></div>{FOOTER}",
                status_code=500,
            )
