import os
import uuid  
import httpx
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, Product, Purchase
from security import get_signed_cookie
 
router = APIRouter() 

SNIPPE_BASE_URL = "https://api.snippe.sh/v1"
MIN_SNIPPE_PAYOUT = 5000.0


def _normalize_tz_phone(raw_phone: str) -> str:
    digits = "".join(ch for ch in (raw_phone or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        return "255" + digits[1:]
    if digits.startswith("255") and len(digits) == 12:
        return digits
    if len(digits) == 9:
        return "255" + digits
    return digits

def is_lipa_polepole_allowed(category: str = "") -> bool:
    """
    Inaruhusu Lipa Pole Pole kwa kategoria zote isipokuwa:
    - Vitabu (book, ebook, pdf, newspaper, gazeti)
    - Music & Video (music, video, audio, media, film, movie)
    - Restaurant (restaurant, food)
    """
    cat = (category or "").strip().lower()
    blocked_keywords = (
        "book",
        "ebook",
        "pdf",
        "newspaper",
        "gazeti",
        "music",
        "video",
        "audio",
        "media",
        "film",
        "movie",
        "restaurant",
        "food",
    )
    return not any(k in cat for k in blocked_keywords)
def _calculate_split(amount: float, item_type: str = "") -> tuple[float, float, float]:
    """
    Inarudisha (gophigo_fee, partner_share, media_share) kulingana na sheria za Gophigo:
    - 50/50: Vitabu (Book), Magazeti (Newspaper), Music
    - 50/40/10: VIP Ticket (50% partner, 40% Gophigo, 10% media)
    - 90/10: Apartments, Halls, Hotels, Lodges, Restaurants
    - 95/5: Supermarket, Maduka, Showroom/Car, Hardware, Bus Ticket, Tiketi zote za kawaida, Matamasha, Cruise
    """
    amt = max(0.0, float(amount or 0.0))
    cat = (item_type or "").strip().lower()

    if any(k in cat for k in ("vip ticket", "vip_ticket", "vip-bid", "vip")):
        gophigo_fee = round(amt * 0.40, 2)
        media_share = round(amt * 0.10, 2)
        partner_share = round(max(0.0, amt - gophigo_fee - media_share), 2)
        return gophigo_fee, partner_share, media_share

    if any(k in cat for k in ("book", "ebook", "pdf", "newspaper", "magazeti", "music", "audio")):
        gophigo_fee = round(amt * 0.50, 2)
        partner_share = round(max(0.0, amt - gophigo_fee), 2)
        return gophigo_fee, partner_share, 0.0

    if any(
        k in cat
        for k in (
            "apartment",
            "hall",
            "hotel",
            "lodge",
            "stay",
            "restaurant",
            "food",
        )
    ):
        gophigo_fee = round(amt * 0.10, 2)
        partner_share = round(max(0.0, amt - gophigo_fee), 2)
        return gophigo_fee, partner_share, 0.0

    if any(
        k in cat
        for k in (
            "supermarket",
            "shop",
            "duka",
            "showroom",
            "car",
            "hardware",
            "bus",
            "ticket",
            "fun",
            "concert",
            "tamasha",
            "festival",
            "cruise",
            "yacht",
            "lipapolepole",
        )
    ):
        gophigo_fee = round(amt * 0.05, 2)
        partner_share = round(max(0.0, amt - gophigo_fee), 2)
        return gophigo_fee, partner_share, 0.0

    # Default ya tahadhari kwa kategoria mpya
    gophigo_fee = round(amt * 0.10, 2)
    partner_share = round(max(0.0, amt - gophigo_fee), 2)
    return gophigo_fee, partner_share, 0.0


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
    raw_digits = "".join(ch for ch in (payout_account or "") if ch.isdigit())

    # Lipa Namba / Merchant Till haipiti kwenye channel="mobile" ya namba za simu za kawaida
    if any(k in method_clean for k in ("lipa", "till", "merchant")):
        print(
            f"[SNIPPE PAYOUT SKIP-LIPA] method={payout_method} dest={raw_digits or payout_account} "
            f"amt={int(round(amount))} -> Lipa Namba requires bank/till settlement flow"
        )
        return False, f"LIPA_NAMBA_PENDING:{raw_digits or (payout_account or '').strip()}"

    if "bank" in method_clean or "benki" in method_clean:
        channel = "bank"
        target_display = raw_digits or (payout_account or "").strip()
        payload = {
            "amount": int(round(amount)),
            "currency": "TZS",
            "channel": "bank",
            "recipient_account": target_display,
            "recipient_name": recipient_name or "Gophigo Partner",
            "narration": narration[:60],
            "idempotency_key": idempotency_key,
        }
    else:
        channel = "mobile"
        if raw_digits.startswith("0") and len(raw_digits) == 10:
            mobile_dest = "255" + raw_digits[1:]
        elif len(raw_digits) == 9:
            mobile_dest = "255" + raw_digits
        else:
            mobile_dest = raw_digits
        target_display = mobile_dest
        payload = {
            "amount": int(round(amount)),
            "currency": "TZS",
            "channel": "mobile",
            "recipient_phone": mobile_dest,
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
            f"dest={target_display} amt={int(round(amount))} status={resp.status_code} body={resp.text[:300]}"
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

@router.post("/pay-product/{product_id}")
def pay_product_checkout(
    request: Request,
    product_id: int,
    phone: str = Form(...),
    supporter_tier: str = Form("Standard"),
    custom_vip_amount: str = Form(""),
    promo_code: str = Form(""),
    payment_plan: str = Form("full"),
):
    plan_clean = (payment_plan or "full").strip().lower()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url=f"/customer-login?next=/checkout-product/{product_id}", status_code=303)

    norm_phone = _normalize_tz_phone(phone)
    if not norm_phone or len(norm_phone) != 12:
        return HTMLResponse(
            "<script>alert('❌ Namba ya simu si sahihi. Weka kama 0784828248'); window.history.back();</script>",
            status_code=400,
        )

    with Session(engine) as session:
        product = session.get(Product, product_id)
        if not product:
            return HTMLResponse("<h3>Bidhaa haikupatikana.</h3>", status_code=404)

        customer = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        if not customer:
            return RedirectResponse(url=f"/customer-login?next=/checkout-product/{product_id}", status_code=303)

        base_price = float(product.price or 0)
        tier = (supporter_tier or "Standard").strip()

        if tier == "VIP Supporter":
            amount = base_price * 2
        elif tier == "Executive Producer":
            amount = base_price * 5
        elif tier == "Super VIP":
            try:
                amount = max(10000.0, float(custom_vip_amount or 10000.0))
            except ValueError:
                amount = 10000.0
        else:
            amount = base_price

        item_category = product.category or "Book"
        gophigo_fee, partner_share, media_share = _calculate_split(amount, item_category)
        ref = f"GPH-{uuid.uuid4().hex[:8].upper()}"
        delivery_pin = f"{uuid.uuid4().int % 9000 + 1000}"
        if plan_clean in ("installment", "lipapolepole", "partial") and not is_lipa_polepole_allowed(item_category):
            return HTMLResponse(
                "<script>alert('❌ Lipa Pole Pole hairuhusiwi kwenye Vitabu, Music & Video, wala Restaurant.'); window.history.back();</script>",
                status_code=400,
            )

        purchase_kwargs = dict(
            customer_id=customer.id,
            author_id=product.author_id,
            product_id=product.id,
            book_title=product.title,
            format_bought=item_category,
            supporter_tier=tier,
            phone_number=norm_phone,
            reference=ref,
            status="pending",
            payout_status="pending",
            amount_paid=amount,
            gophigo_fee=gophigo_fee,
            partner_share=partner_share,
            pdf_file=product.file_url,
        )
        if hasattr(Purchase, "delivery_pin"):
            purchase_kwargs["delivery_pin"] = delivery_pin
        if hasattr(Purchase, "delivery_verified"):
            purchase_kwargs["delivery_verified"] = False

        purchase = Purchase(**purchase_kwargs)
        session.add(purchase)
        session.commit()

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        if not snippe_key:
            return HTMLResponse(
                "<script>alert('❌ SNIPPE_API_KEY haipo kwenye Render!'); window.history.back();</script>",
                status_code=500,
            )

        name_parts = (customer.fullname or "Mteja Gophigo").strip().split()
        first_name = name_parts[0] if name_parts else "Mteja"
        last_name = name_parts[-1] if len(name_parts) > 1 else "Gophigo"

        payload = {
            "payment_type": "mobile",
            "details": {
                "amount": int(round(amount)),
                "currency": "TZS",
            },
            "phone_number": norm_phone,
            "customer": {
                "firstname": first_name,
                "lastname": last_name,
                "email": customer.email or "customer@gophigo.co.tz",
            },
            "webhook_url": "https://www.gophigo.co.tz/payments/webhook",
            "metadata": {
                "purchase_reference": ref,
            },
        }

        try:
            resp = httpx.post(
                f"{SNIPPE_BASE_URL}/payments",
                json=payload,
                headers={
                    "Authorization": f"Bearer {snippe_key}",
                    "Content-Type": "application/json",
                },
                timeout=20.0,
            )
            print(
                f"[SNIPPE CHECKOUT] ref={ref} cat={item_category} phone={norm_phone} "
                f"amt={int(round(amount))} status={resp.status_code} body={resp.text[:300]}"
            )
            if resp.status_code not in (200, 201):
                return HTMLResponse(
                    f"<div style='max-width:520px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px; font-family:Poppins,sans-serif;'>"
                    f"<h3>Snippe Error (HTTP {resp.status_code})</h3><p>{resp.text[:300]}</p>"
                    f"<a href='/checkout-product/{product_id}'>Rudi Checkout</a></div>",
                    status_code=400,
                )
        except Exception as exc:
            print(f"[SNIPPE CHECKOUT ERR] {exc}")
            return HTMLResponse(
                f"<div style='max-width:520px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px; font-family:Poppins,sans-serif;'>"
                f"<h3>Hitilafu ya Mtandao</h3><p>{exc}</p>"
                f"<a href='/checkout-product/{product_id}'>Rudi Checkout</a></div>",
                status_code=500,
            )

        return HTMLResponse(
            f"""
            <div style="max-width:480px; margin:50px auto; background:white; padding:28px; border-radius:14px; text-align:center; font-family:Poppins,Arial,sans-serif; box-shadow:0 6px 20px rgba(0,0,0,0.08);">
                <h2 style="color:#16a34a; margin-top:0;">📲 Ombi la Malipo Limetumwa!</h2>
                <p>Tafadhali angalia simu yako (<strong>{norm_phone}</strong>) na weka PIN yako kukamilisha malipo ya <strong>TZS {amount:,.0f}</strong>.</p>
                <p style="font-size:13px; color:#64748b;">Kumbukumbu: <strong>{ref}</strong></p>
                <a href="/my-library" style="display:inline-block; margin-top:14px; background:#2c3e50; color:white; padding:12px 24px; border-radius:8px; text-decoration:none; font-weight:700;">Fungua Maktaba Yangu</a>
            </div>
            """,
            status_code=200,
        )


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

        author = session.get(Author, purchase.author_id) if purchase.author_id else None
        product = None
        prod_id = getattr(purchase, "product_id", None)
        if prod_id:
            product = session.get(Product, prod_id)

        item_type = (
            (getattr(product, "category", None) if product else None)
            or getattr(purchase, "format_bought", None)
            or ""
        )
        paid_amt = float(purchase.amount_paid or 0.0)
        gophigo_fee, partner_share, media_share = _calculate_split(paid_amt, item_type)

        purchase.status = "paid"
        purchase.gophigo_fee = gophigo_fee
        purchase.partner_share = partner_share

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

        unsettled_purchases = session.exec(
            select(Purchase).where(
                Purchase.author_id == purchase.author_id,
                Purchase.status == "paid",
                Purchase.payout_status.in_(["pending", "queued_below_min", "missing_recipient_account"]),
            )
        ).all()

        total_due_partner = round(
            partner_share
            + sum(
                float(up.partner_share or 0.0)
                for up in unsettled_purchases
                if up.id != purchase.id
            ),
            2,
        )

        if not payout_account:
            purchase.payout_status = "missing_recipient_account"
        elif snippe_key and total_due_partner >= MIN_SNIPPE_PAYOUT:
            ok, out_ref = _send_snippe_disbursement(
                snippe_key=snippe_key,
                payout_method=payout_method,
                payout_account=payout_account,
                recipient_name=payout_name,
                amount=total_due_partner,
                narration=f"Gophigo Payout {purchase.reference}",
                idempotency_key=f"PAYOUT-{purchase.reference}-{uuid.uuid4().hex[:6]}",
            )
            if ok:
                for up in unsettled_purchases:
                    up.payout_status = f"sent:{out_ref}"
                    up.payout_ref = out_ref
                    session.add(up)
                purchase.payout_status = f"sent:{out_ref}"
                purchase.payout_ref = out_ref
            elif str(out_ref).startswith("LIPA_NAMBA_PENDING:"):
                purchase.payout_status = "queued_lipa_namba"
                purchase.payout_ref = f"LIPA:{payout_account}"
            else:
                purchase.payout_status = f"failed:{out_ref[:60]}"
        else:
            purchase.payout_status = "queued_below_min"
            print(
                f"[SNIPPE PAYOUT QUEUED] ref={purchase.reference} author_id={purchase.author_id} "
                f"cat={item_type} partner_share={partner_share} total_due={total_due_partner} "
                f"media_share={media_share} min={MIN_SNIPPE_PAYOUT}"
            )

        session.add(purchase)
        session.commit()

        return JSONResponse({
            "ok": True,
            "reference": purchase.reference,
            "category": item_type,
            "amount_paid": paid_amt,
            "partner_share": partner_share,
            "gophigo_fee": gophigo_fee,
            "media_share": media_share,
            "total_due_partner": total_due_partner,
            "payout_method": payout_method,
            "recipient_used": payout_account or "NONE",
            "payout_status": purchase.payout_status,
        })


@router.post("/verify-delivery-pin")
def verify_delivery_pin(
    request: Request,
    reference: str = Form(...),
    pin: str = Form(...),
):
    author_email = get_signed_cookie(request, "author_email")
    admin_session = get_signed_cookie(request, "admin_session")
    if not author_email and admin_session != "true":
        return RedirectResponse(url="/login", status_code=303)

    ref_clean = (reference or "").strip().upper()
    pin_clean = "".join(ch for ch in (pin or "") if ch.isdigit())

    with Session(engine) as session:
        purchase = session.exec(
            select(Purchase).where(Purchase.reference == ref_clean)
        ).first()

        if not purchase:
            return HTMLResponse(
                "<script>alert('❌ Oda/Reference haikupatikana.'); window.history.back();</script>",
                status_code=404,
            )

        if author_email and admin_session != "true":
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author or purchase.author_id != author.id:
                return HTMLResponse(
                    "<script>alert('❌ Huna ruhusa ya kuthibitisha oda hii.'); window.history.back();</script>",
                    status_code=403,
                )

        expected_pin = str(getattr(purchase, "delivery_pin", "") or "").strip()
        if not expected_pin or pin_clean != expected_pin:
            return HTMLResponse(
                "<script>alert('❌ Delivery PIN si sahihi. Hakikisha boda amepata PIN halisi kutoka kwa mteja.'); window.history.back();</script>",
                status_code=400,
            )

        if hasattr(purchase, "delivery_verified"):
            purchase.delivery_verified = True
        if hasattr(purchase, "status") and str(purchase.status or "").lower() == "paid":
            if hasattr(purchase, "delivery_status"):
                purchase.delivery_status = "delivered"

        session.add(purchase)
        session.commit()

    return HTMLResponse(
        f"""
        <div style="max-width:480px; margin:50px auto; background:white; padding:28px; border-radius:14px; text-align:center; font-family:Poppins,Arial,sans-serif; box-shadow:0 6px 20px rgba(0,0,0,0.08);">
            <h2 style="color:#16a34a; margin-top:0;">✅ Delivery PIN Imethibitishwa!</h2>
            <p>Oda <strong>{ref_clean}</strong> imethibitishwa kuwa mzigo umefika kwa mteja.</p>
            <p style="font-size:13.5px; color:#334155;">Sasa unaweza kumkabidhi boda/msafirishaji nauli yake moja kwa moja.</p>
            <a href="/author-dashboard" style="display:inline-block; margin-top:14px; background:#0f172a; color:white; padding:11px 22px; border-radius:8px; text-decoration:none; font-weight:700;">Rudi Dashboard</a>
        </div>
        """,
        status_code=200,
    )
