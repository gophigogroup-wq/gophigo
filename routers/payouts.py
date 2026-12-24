from datetime import datetime, timezone
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, PayoutRequest, Purchase
from security import get_signed_cookie

router = APIRouter()

MIN_PAYOUT_TZS = 5000.0


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _is_paid_purchase(p: Purchase) -> bool:
    return str(getattr(p, "status", "") or "").lower() in ["paid", "completed", "success"]


def _author_wallet_summary(session: Session, author: Author) -> dict:
    purchases = session.exec(select(Purchase).where(Purchase.author_id == author.id)).all()
    total_earned = 0.0
    for p in purchases:
        if not _is_paid_purchase(p):
            continue
        amt = float(p.amount_paid or 0.0)
        if amt <= 0:
            amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
        ref_comm = float(p.referral_commission or 0.0)
        total_earned += max(0.0, amt - ref_comm) * 0.50

    requests = session.exec(
        select(PayoutRequest)
        .where(PayoutRequest.account_type == "author", PayoutRequest.account_id == author.id)
        .order_by(PayoutRequest.id.desc())
    ).all()

    paid_out = sum(r.amount for r in requests if r.status == "Paid")
    pending = sum(r.amount for r in requests if r.status == "Pending")
    available = max(0.0, round(total_earned - paid_out - pending, 2))

    queued_rows = [
        p for p in purchases
        if _is_paid_purchase(p)
        and str(getattr(p, "payout_status", "") or "") in ("queued_below_min", "pending", "missing_recipient_account")
    ]
    sent_rows = [
        p for p in reversed(purchases)
        if str(getattr(p, "payout_status", "") or "").startswith("sent")
    ]
    queued_total = round(sum(float(p.partner_share or 0.0) for p in queued_rows), 2)

    return {
        "total_earned": round(total_earned, 2),
        "paid_out": round(paid_out, 2),
        "pending": round(pending, 2),
        "available": available,
        "requests": requests,
        "queued_total": queued_total,
        "sent_rows": sent_rows,
    }


def _customer_wallet_summary(session: Session, customer: Customer) -> dict:
    referrals = session.exec(select(Purchase).where(Purchase.referrer_id == customer.id)).all()
    total_earned = sum(
        float(p.referral_commission or 0.0) for p in referrals if _is_paid_purchase(p)
    )

    requests = session.exec(
        select(PayoutRequest)
        .where(PayoutRequest.account_type == "customer", PayoutRequest.account_id == customer.id)
        .order_by(PayoutRequest.id.desc())
    ).all()

    paid_out = sum(r.amount for r in requests if r.status == "Paid")
    pending = sum(r.amount for r in requests if r.status == "Pending")
    available = max(0.0, round(total_earned - paid_out - pending, 2))

    return {
        "total_earned": round(total_earned, 2),
        "paid_out": round(paid_out, 2),
        "pending": round(pending, 2),
        "available": available,
        "requests": requests,
        "queued_total": 0.0,
        "sent_rows": [],
    }


@router.get("/payouts", response_class=HTMLResponse)
def payouts_wallet_page(request: Request, msg: str = None, err: str = None):
    get_navbar, FOOTER = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    customer_email = get_signed_cookie(request, "customer_email")

    if not author_email and not customer_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        is_author = False
        if author_email:
            user = session.exec(select(Author).where(Author.email == author_email)).first()
            if not user:
                return RedirectResponse(url="/login", status_code=303)
            is_author = True
            role_title = "Creator & Partner Royalty Wallet (50% Share)"
            back_url = "/author-dashboard"
            default_phone = user.phone_number or ""
            summary = _author_wallet_summary(session, user)
        else:
            user = session.exec(select(Customer).where(Customer.email == customer_email)).first()
            if not user:
                return RedirectResponse(url="/customer-login", status_code=303)
            role_title = "Affiliate Commission Wallet (5% Referral Share)"
            back_url = "/my-library"
            default_phone = ""
            summary = _customer_wallet_summary(session, user)

        banner = ""
        if msg:
            banner = f"<div style='background:#d4edda; color:#155724; padding:12px 16px; border-radius:8px; margin-bottom:18px; font-weight:600;'>✅ {msg}</div>"
        elif err:
            banner = f"<div style='background:#fdecea; color:#c0392b; padding:12px 16px; border-radius:8px; margin-bottom:18px; font-weight:600;'>⚠️ {err}</div>"

        rows = ""
        for idx, r in enumerate(summary["requests"], start=1):
            dt = r.created_at.strftime("%d %b %Y, %H:%M") if r.created_at else "-"
            badge_bg = "#d4edda; color:#155724;" if r.status == "Paid" else ("#fdecea; color:#c0392b;" if r.status == "Rejected" else "#fff3cd; color:#856404;")
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{dt}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{r.network} ({r.phone_number})</td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-weight:bold;">{r.amount:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><span style="background:{badge_bg} padding:3px 10px; border-radius:20px; font-size:12px; font-weight:bold;">{r.status}</span></td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-size:12px; color:#555;">{r.tx_reference or r.admin_note or '—'}</td>
            </tr>
            """
        if not rows:
            rows = "<tr><td colspan='6' style='padding:18px; text-align:center; color:#7f8c8d;'>No withdrawal requests submitted yet.</td></tr>"

        auto_payout_blocks = ""
        if is_author:
            queued_total = float(summary.get("queued_total") or 0.0)
            remaining_to_5000 = max(0.0, round(MIN_PAYOUT_TZS - queued_total, 2))
            progress_pct = min(100.0, (queued_total / MIN_PAYOUT_TZS) * 100.0)
            sent_rows = summary.get("sent_rows") or []

            sent_table_rows = "".join(
                f"""
                <tr style="border-bottom:1px solid #e2e8f0;">
                    <td style="padding:9px; font-family:monospace; font-size:12.5px;">{p.reference}</td>
                    <td style="padding:9px;">{str(p.book_title or '').replace('<', '&lt;')}</td>
                    <td style="padding:9px; font-weight:800; color:#16a34a;">TZS {float(p.partner_share or 0):,.0f}</td>
                    <td style="padding:9px; font-size:12px; color:#334155;">{str(getattr(p, 'payout_status', '') or 'sent').replace('<', '&lt;')}</td>
                </tr>
                """
                for p in sent_rows
            ) or "<tr><td colspan='4' style='padding:14px; text-align:center; color:#64748b;'>Bado hakuna payout iliyotumwa.</td></tr>"

            auto_payout_blocks = f"""
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:22px; border-left:5px solid #f59e0b;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <div>
                        <span style="background:#fef3c7; color:#92400e; padding:3px 10px; border-radius:999px; font-size:11.5px; font-weight:800;">⏳ SALIO LINALOSUBIRI PAYOUT (MIN TZS 5,000)</span>
                        <h3 style="margin:8px 0 4px; font-size:22px; color:#0f172a;">TZS {queued_total:,.0f}</h3>
                        <p style="margin:0; font-size:13px; color:#475569;">
                            {"Tayari imefikia kiwango cha kutumwa kiotomatiki!" if remaining_to_5000 == 0 else f"Imebaki <strong>TZS {remaining_to_5000:,.0f}</strong> kufikia TZS 5,000 ili itumwe kiotomatiki kwenye akaunti yako."}
                        </p>
                    </div>
                    <div style="min-width:190px; text-align:right; font-size:12.5px; font-weight:700; color:#0f172a;">
                        {progress_pct:.0f}% ya TZS 5,000
                    </div>
                </div>
                <div style="background:#e2e8f0; height:10px; border-radius:999px; overflow:hidden; margin-top:12px;">
                    <div style="background:#16a34a; width:{progress_pct:.1f}%; height:100%;"></div>
                </div>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:22px; overflow-x:auto;">
                <h3 style="margin:0 0 12px; color:#0f172a;">✅ Historia ya Malipo Yaliyotumwa (Sent Payouts)</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                    <thead>
                        <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                            <th style="padding:9px;">Ref</th>
                            <th style="padding:9px;">Bidhaa / Kitabu</th>
                            <th style="padding:9px;">Mgao Wako</th>
                            <th style="padding:9px;">Hali ya Payout</th>
                        </tr>
                    </thead>
                    <tbody>{sent_table_rows}</tbody>
                </table>
            </div>
            """

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:960px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:18px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">💸 {role_title}</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d; font-size:13.5px;">Account: <strong>{user.fullname}</strong> ({user.email})</p>
                        </div>
                        <a href="{back_url}" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Back</a>
                    </div>

                    {banner}

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:14px; margin-bottom:22px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Lifetime Earnings</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{summary['total_earned']:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Available to Withdraw</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{summary['available']:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #f39c12; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Pending Settlement</small>
                            <h2 style="margin:6px 0 0; color:#f39c12;">{summary['pending']:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #8e44ad; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Paid Out</small>
                            <h2 style="margin:6px 0 0; color:#8e44ad;">{summary['paid_out']:,.0f} TZS</h2>
                        </div>
                    </div>

                    {auto_payout_blocks}

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:24px;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Request Mobile Money Payout</h3>
                        <form action="/payouts/request" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:12px; align-items:end;">
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Mobile Network:</label>
                                <select name="network" required style="width:100%; padding:10px; margin-top:5px; box-sizing:border-box;">
                                    <option value="M-Pesa">Vodacom M-Pesa</option>
                                    <option value="Mixx by Yas">Mixx by Yas (Tigo Pesa)</option>
                                    <option value="Airtel Money">Airtel Money</option>
                                    <option value="Halopesa">Halopesa</option>
                                </select>
                            </div>
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Mobile Money Number:</label>
                                <input type="tel" name="phone_number" value="{default_phone}" placeholder="e.g. 0754123456" required style="width:100%; padding:10px; margin-top:5px; box-sizing:border-box;">
                            </div>
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Amount (Min {MIN_PAYOUT_TZS:,.0f} TZS):</label>
                                <input type="number" name="amount" min="{int(MIN_PAYOUT_TZS)}" max="{int(summary['available'])}" step="100" value="{int(summary['available']) if summary['available'] >= MIN_PAYOUT_TZS else ''}" required style="width:100%; padding:10px; margin-top:5px; box-sizing:border-box;">
                            </div>
                            <button type="submit" style="background:#2ecc71; color:white; border:none; padding:11px 16px; border-radius:6px; font-weight:bold; cursor:pointer;">Withdraw Now</button>
                        </form>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Withdrawal History</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">S/N</th>
                                <th style="padding:10px;">Date</th>
                                <th style="padding:10px;">Destination</th>
                                <th style="padding:10px;">Amount</th>
                                <th style="padding:10px;">Status</th>
                                <th style="padding:10px;">Receipt / Note</th>
                            </tr>
                            {rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.post("/payouts/request")
def submit_payout_request(
    request: Request,
    network: str = Form(...),
    phone_number: str = Form(...),
    amount: float = Form(...),
):
    author_email = get_signed_cookie(request, "author_email")
    customer_email = get_signed_cookie(request, "customer_email")

    if not author_email and not customer_email:
        return RedirectResponse(url="/login", status_code=303)

    if amount < MIN_PAYOUT_TZS:
        return RedirectResponse(url=f"/payouts?err=Minimum+withdrawal+is+{int(MIN_PAYOUT_TZS)}+TZS", status_code=303)

    with Session(engine) as session:
        if author_email:
            user = session.exec(select(Author).where(Author.email == author_email)).first()
            if not user:
                return RedirectResponse(url="/login", status_code=303)
            summary = _author_wallet_summary(session, user)
            acct_type = "author"
        else:
            user = session.exec(select(Customer).where(Customer.email == customer_email)).first()
            if not user:
                return RedirectResponse(url="/customer-login", status_code=303)
            summary = _customer_wallet_summary(session, user)
            acct_type = "customer"

        if amount > summary["available"]:
            return RedirectResponse(url="/payouts?err=Requested+amount+exceeds+available+balance", status_code=303)

        session.add(
            PayoutRequest(
                account_type=acct_type,
                account_id=user.id,
                recipient_name=user.fullname,
                phone_number=phone_number.strip(),
                network=network.strip(),
                amount=round(amount, 2),
                status="Pending",
            )
        )
        session.commit()

    return RedirectResponse(url="/payouts?msg=Withdrawal+request+submitted+for+settlement", status_code=303)


@router.get("/admin/payouts", response_class=HTMLResponse)
def admin_payouts_desk(request: Request):
    get_navbar, FOOTER = _shared_ui()
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        all_reqs = session.exec(select(PayoutRequest).order_by(PayoutRequest.id.desc())).all()
        pending_total = sum(r.amount for r in all_reqs if r.status == "Pending")
        paid_total = sum(r.amount for r in all_reqs if r.status == "Paid")

        rows = ""
        for idx, r in enumerate(all_reqs, start=1):
            dt = r.created_at.strftime("%d %b %Y, %H:%M") if r.created_at else "-"
            role_tag = "Creator (50%)" if r.account_type == "author" else "Affiliate (5%)"
            if r.status == "Pending":
                action_cell = f"""
                <form action="/admin/payouts/{r.id}/settle" method="POST" style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
                    <input type="text" name="tx_reference" placeholder="M-Pesa / Tigo Ref" required style="padding:5px 8px; border:1px solid #ccc; border-radius:4px; font-size:12px; width:135px;">
                    <button type="submit" name="decision" value="Paid" style="background:#2ecc71; color:white; border:none; padding:6px 10px; border-radius:4px; font-weight:bold; cursor:pointer; font-size:12px;">✓ Mark Paid</button>
                    <button type="submit" name="decision" value="Rejected" formnovalidate style="background:#e74c3c; color:white; border:none; padding:6px 10px; border-radius:4px; font-weight:bold; cursor:pointer; font-size:12px;">Reject</button>
                </form>
                """
            else:
                color = "#155724" if r.status == "Paid" else "#c0392b"
                action_cell = f"<strong style='color:{color};'>{r.status}</strong> <small style='color:#666;'>({r.tx_reference or r.admin_note or ''})</small>"

            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{dt}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{r.recipient_name}</strong><br><small style="color:#666;">{role_tag}</small></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{r.network}<br><strong>{r.phone_number}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-weight:bold; color:#2c3e50;">{r.amount:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{action_cell}</td>
            </tr>
            """
        if not rows:
            rows = "<tr><td colspan='6' style='padding:20px; text-align:center; color:#7f8c8d;'>No payout requests yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1100px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50;">🏦 Executive Payout Settlement Desk</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d;">Pending Liability: <strong>{pending_total:,.0f} TZS</strong> • Settled Total: <strong>{paid_total:,.0f} TZS</strong></p>
                        </div>
                        <a href="/admin" style="background:#2c3e50; color:white; padding:10px 18px; border-radius:6px; text-decoration:none; font-weight:bold;">← Back to Admin Center</a>
                    </div>

                    <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">S/N</th>
                                <th style="padding:10px;">Requested</th>
                                <th style="padding:10px;">Partner / Affiliate</th>
                                <th style="padding:10px;">Mobile Money</th>
                                <th style="padding:10px;">Amount</th>
                                <th style="padding:10px;">Settlement Action</th>
                            </tr>
                            {rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.post("/admin/payouts/{payout_id}/settle")
def settle_payout_request(
    request: Request,
    payout_id: int,
    decision: str = Form(...),
    tx_reference: str = Form(None),
):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        pr = session.get(PayoutRequest, payout_id)
        if pr and pr.status == "Pending":
            pr.status = "Paid" if decision == "Paid" else "Rejected"
            pr.tx_reference = tx_reference.strip() if (tx_reference and decision == "Paid") else None
            pr.admin_note = "Rejected by Admin" if decision != "Paid" else "Settled via Mobile Money"
            pr.processed_at = datetime.now(timezone.utc)
            session.add(pr)
            session.commit()

    return RedirectResponse(url="/admin/payouts", status_code=303)
