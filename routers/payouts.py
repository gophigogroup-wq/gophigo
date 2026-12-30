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
        and str(getattr(p, "payout_status", "") or "") in (
            "queued_below_min",
            "queued_lipa_namba",
            "pending",
            "missing_recipient_account",
        )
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
            role_title = "Creator & Partner Royalty Wallet"
            role_badge = "50% AUTHOR ROYALTY SHARE"
            back_url = "/author-dashboard"
            default_phone = user.phone_number or ""
            summary = _author_wallet_summary(session, user)
        else:
            user = session.exec(select(Customer).where(Customer.email == customer_email)).first()
            if not user:
                return RedirectResponse(url="/customer-login", status_code=303)
            role_title = "Affiliate Commission Wallet"
            role_badge = "5% REFERRAL SHARE"
            back_url = "/my-library"
            default_phone = ""
            summary = _customer_wallet_summary(session, user)

        banner = ""
        if msg:
            banner = f"""
            <div style="background:#ecfdf5; border:1px solid #6ee7b7; color:#065f46; padding:14px 18px; border-radius:12px; margin-bottom:20px; font-weight:600; display:flex; align-items:center; gap:8px;">
                <span>✅</span><span>{str(msg).replace('<', '&lt;')}</span>
            </div>
            """
        elif err:
            banner = f"""
            <div style="background:#fef2f2; border:1px solid #fca5a5; color:#991b1b; padding:14px 18px; border-radius:12px; margin-bottom:20px; font-weight:600; display:flex; align-items:center; gap:8px;">
                <span>⚠️</span><span>{str(err).replace('<', '&lt;')}</span>
            </div>
            """

        rows = ""
        for idx, r in enumerate(summary["requests"], start=1):
            dt = r.created_at.strftime("%d %b %Y, %H:%M") if r.created_at else "-"
            if r.status == "Paid":
                badge_style = "background:#dcfce7; color:#166534; border:1px solid #86efac;"
            elif r.status == "Rejected":
                badge_style = "background:#fee2e2; color:#991b1b; border:1px solid #fca5a5;"
            else:
                badge_style = "background:#fef3c7; color:#92400e; border:1px solid #fcd34d;"

            rows += f"""
            <tr style="border-bottom:1px solid #f1f5f9;">
                <td style="padding:12px 14px; color:#64748b; font-weight:600;">#{idx}</td>
                <td style="padding:12px 14px; color:#334155;">{dt}</td>
                <td style="padding:12px 14px;"><strong>{str(r.network or '').replace('<', '&lt;')}</strong><br><span style="font-size:12px; color:#64748b; font-family:monospace;">{str(r.phone_number or '').replace('<', '&lt;')}</span></td>
                <td style="padding:12px 14px; font-weight:800; color:#0f172a;">TZS {r.amount:,.0f}</td>
                <td style="padding:12px 14px;"><span style="{badge_style} padding:4px 11px; border-radius:999px; font-size:11.5px; font-weight:700;">{r.status}</span></td>
                <td style="padding:12px 14px; font-size:12px; color:#475569; font-family:monospace;">{str(r.tx_reference or r.admin_note or '—').replace('<', '&lt;')}</td>
            </tr>
            """
        if not rows:
            rows = "<tr><td colspan='6' style='padding:24px; text-align:center; color:#94a3b8; font-size:13.5px;'>Bado hakuna maombi ya kutoa pesa yaliyowasilishwa.</td></tr>"

        auto_payout_blocks = ""
        if is_author:
            queued_total = float(summary.get("queued_total") or 0.0)
            remaining_to_5000 = max(0.0, round(MIN_PAYOUT_TZS - queued_total, 2))
            progress_pct = min(100.0, (queued_total / MIN_PAYOUT_TZS) * 100.0)
            sent_rows = summary.get("sent_rows") or []

            sent_table_rows = "".join(
                f"""
                <tr style="border-bottom:1px solid #f1f5f9;">
                    <td style="padding:11px 14px; font-family:monospace; font-size:12.5px; color:#0f172a; font-weight:700;">{str(p.reference or '').replace('<', '&lt;')}</td>
                    <td style="padding:11px 14px; color:#1e293b; font-weight:600;">{str(p.book_title or '').replace('<', '&lt;')}</td>
                    <td style="padding:11px 14px; font-weight:800; color:#16a34a;">TZS {float(p.partner_share or 0):,.0f}</td>
                    <td style="padding:11px 14px;"><span style="background:#dcfce7; color:#166534; border:1px solid #86efac; padding:3px 10px; border-radius:999px; font-size:11.5px; font-weight:700; font-family:monospace;">{str(getattr(p, 'payout_status', '') or 'sent').replace('<', '&lt;')}</span></td>
                </tr>
                """
                for p in sent_rows
            ) or "<tr><td colspan='4' style='padding:20px; text-align:center; color:#94a3b8; font-size:13.5px;'>Bado hakuna malipo ya kiotomatiki yaliyotumwa.</td></tr>"

            queue_note = (
                "🎉 Tayari imefikia kiwango cha chini cha TZS 5,000 na itatumwa kiotomatiki kwenye muamala unaofuata!"
                if remaining_to_5000 == 0
                else f"Imebaki <strong>TZS {remaining_to_5000:,.0f}</strong> kufikia TZS 5,000 ili itumwe kiotomatiki kupitia Snippe."
            )

            auto_payout_blocks = f"""
            <div style="background:white; padding:22px 24px; border-radius:16px; box-shadow:0 8px 24px rgba(15,23,42,0.06); margin-bottom:22px; border:1px solid #e2e8f0;">
                <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px;">
                    <div>
                        <span style="background:#fef3c7; color:#92400e; border:1px solid #fcd34d; padding:4px 12px; border-radius:999px; font-size:11px; font-weight:800; letter-spacing:0.4px;">
                            ⏳ AUTO-PAYOUT QUEUE • MIN TZS 5,000
                        </span>
                        <div style="font-size:26px; font-weight:900; color:#0f172a; margin:10px 0 4px;">
                            TZS {queued_total:,.0f}
                        </div>
                        <p style="margin:0; font-size:13px; color:#475569; line-height:1.5;">
                            {queue_note}
                        </p>
                    </div>
                    <div style="background:#f8fafc; border:1px solid #e2e8f0; padding:10px 14px; border-radius:12px; text-align:right; min-width:150px;">
                        <div style="font-size:11px; font-weight:700; color:#64748b; text-transform:uppercase;">Kiwango cha Kutuma</div>
                        <div style="font-size:18px; font-weight:900; color:#0f172a; margin-top:2px;">{progress_pct:.0f}%</div>
                        <div style="font-size:11.5px; color:#16a34a; font-weight:700;">ya TZS 5,000</div>
                    </div>
                </div>
                <div style="background:#e2e8f0; height:11px; border-radius:999px; overflow:hidden; margin-top:16px;">
                    <div style="background:linear-gradient(90deg, #f59e0b, #16a34a); width:{progress_pct:.1f}%; height:100%; border-radius:999px; transition:width 0.3s ease;"></div>
                </div>
            </div>

            <div style="background:white; border-radius:16px; box-shadow:0 8px 24px rgba(15,23,42,0.06); margin-bottom:22px; border:1px solid #e2e8f0; overflow:hidden;">
                <div style="padding:18px 22px; border-bottom:1px solid #e2e8f0; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                    <div>
                        <h3 style="margin:0; color:#0f172a; font-size:16px;">✅ Historia ya Malipo Yaliyotumwa (Sent Payouts)</h3>
                        <small style="color:#64748b;">Miamala ya mgao iliyokamilika na kutumwa kupitia Snippe</small>
                    </div>
                    <span style="background:#f0fdf4; color:#15803d; border:1px solid #bbf7d0; padding:4px 11px; border-radius:999px; font-size:11.5px; font-weight:800;">{len(sent_rows)} Settled</span>
                </div>
                <div style="overflow-x:auto;">
                    <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                        <thead>
                            <tr style="background:#0f172a; color:#f8fafc; font-size:12px; text-transform:uppercase; letter-spacing:0.4px;">
                                <th style="padding:12px 14px;">Reference</th>
                                <th style="padding:12px 14px;">Bidhaa / Kitabu</th>
                                <th style="padding:12px 14px;">Mgao Wako</th>
                                <th style="padding:12px 14px;">Hali ya Payout</th>
                            </tr>
                        </thead>
                        <tbody>{sent_table_rows}</tbody>
                    </table>
                </div>
            </div>
            """

        user_name_safe = str(user.fullname or "").replace("<", "&lt;")
        user_email_safe = str(user.email or "").replace("<", "&lt;")
        default_phone_safe = str(default_phone or "").replace('"', "&quot;")

        return HTMLResponse(
            content=f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{role_title} — Gophigo</title>
                <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
                <style>
                    .wallet-card {{
                        background: white;
                        padding: 20px;
                        border-radius: 16px;
                        border: 1px solid #e2e8f0;
                        box-shadow: 0 6px 20px rgba(15, 23, 42, 0.05);
                        transition: transform 0.2s ease, box-shadow 0.2s ease;
                    }}
                    .wallet-card:hover {{
                        transform: translateY(-3px);
                        box-shadow: 0 12px 26px rgba(15, 23, 42, 0.09);
                    }}
                    .wallet-input {{
                        width: 100%;
                        padding: 11px 12px;
                        border: 1px solid #cbd5e1;
                        border-radius: 9px;
                        font-size: 14px;
                        font-family: inherit;
                        box-sizing: border-box;
                        background: #f8fafc;
                        color: #0f172a;
                    }}
                    .wallet-input:focus {{
                        outline: none;
                        border-color: #16a34a;
                        background: #ffffff;
                    }}
                </style>
            </head>
            <body style="font-family:'Poppins', Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
                {get_navbar(request)}
                <div style="max-width:1020px; margin:28px auto; padding:0 16px;">

                    <div style="background:linear-gradient(135deg, #0f172a 0%, #1e293b 65%, #334155 100%); color:white; padding:24px 26px; border-radius:18px; box-shadow:0 12px 28px rgba(15,23,42,0.16); margin-bottom:22px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:14px;">
                        <div>
                            <span style="background:rgba(250,204,21,0.16); color:#facc15; border:1px solid rgba(250,204,21,0.4); padding:4px 12px; border-radius:999px; font-size:11px; font-weight:800; letter-spacing:0.6px;">
                                💎 {role_badge}
                            </span>
                            <h1 style="margin:10px 0 4px; font-size:clamp(21px, 3.2vw, 27px); font-weight:800; color:#ffffff;">
                                {role_title}
                            </h1>
                            <p style="margin:0; color:#cbd5e1; font-size:13px;">
                                Akaunti: <strong style="color:#ffffff;">{user_name_safe}</strong> • {user_email_safe}
                            </p>
                        </div>
                        <a href="{back_url}" style="background:rgba(255,255,255,0.12); color:#ffffff; border:1px solid rgba(255,255,255,0.22); padding:10px 18px; border-radius:10px; text-decoration:none; font-weight:700; font-size:13px;">
                            ← Rudi Dashboard
                        </a>
                    </div>

                    {banner}

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(215px, 1fr)); gap:14px; margin-bottom:22px;">
                        <div class="wallet-card" style="border-top:4px solid #2563eb;">
                            <div style="font-size:11.5px; font-weight:700; color:#64748b; text-transform:uppercase;">Total Lifetime Earnings</div>
                            <div style="font-size:22px; font-weight:900; color:#0f172a; margin-top:8px;">TZS {summary['total_earned']:,.0f}</div>
                        </div>
                        <div class="wallet-card" style="border-top:4px solid #16a34a;">
                            <div style="font-size:11.5px; font-weight:700; color:#15803d; text-transform:uppercase;">Available to Withdraw</div>
                            <div style="font-size:22px; font-weight:900; color:#16a34a; margin-top:8px;">TZS {summary['available']:,.0f}</div>
                        </div>
                        <div class="wallet-card" style="border-top:4px solid #f59e0b;">
                            <div style="font-size:11.5px; font-weight:700; color:#b45309; text-transform:uppercase;">Pending Settlement</div>
                            <div style="font-size:22px; font-weight:900; color:#d97706; margin-top:8px;">TZS {summary['pending']:,.0f}</div>
                        </div>
                        <div class="wallet-card" style="border-top:4px solid #7c3aed;">
                            <div style="font-size:11.5px; font-weight:700; color:#6d28d9; text-transform:uppercase;">Total Paid Out</div>
                            <div style="font-size:22px; font-weight:900; color:#7c3aed; margin-top:8px;">TZS {summary['paid_out']:,.0f}</div>
                        </div>
                    </div>

                    {auto_payout_blocks}

                    <div style="background:white; padding:24px; border-radius:16px; box-shadow:0 8px 24px rgba(15,23,42,0.06); margin-bottom:24px; border:1px solid #e2e8f0;">
                        <h3 style="margin:0 0 4px; color:#0f172a; font-size:16.5px;">📲 Request Mobile Money Payout</h3>
                        <p style="margin:0 0 16px; color:#64748b; font-size:12.5px;">Kiwango cha chini cha kutoa salio ni <strong>TZS {MIN_PAYOUT_TZS:,.0f}</strong>.</p>
                        <form action="/payouts/request" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:12px; align-items:end;">
                            <div>
                                <label style="display:block; font-size:12px; font-weight:700; color:#334155; margin-bottom:5px;">Mobile Network</label>
                                <select name="network" required class="wallet-input">
                                    <option value="M-Pesa">Vodacom M-Pesa</option>
                                    <option value="Mixx by Yas">Mixx by Yas (Tigo Pesa)</option>
                                    <option value="Airtel Money">Airtel Money</option>
                                    <option value="Halopesa">Halopesa</option>
                                </select>
                            </div>
                            <div>
                                <label style="display:block; font-size:12px; font-weight:700; color:#334155; margin-bottom:5px;">Mobile Money Number</label>
                                <input type="tel" name="phone_number" value="{default_phone_safe}" placeholder="e.g. 0754123456" required class="wallet-input">
                            </div>
                            <div>
                                <label style="display:block; font-size:12px; font-weight:700; color:#334155; margin-bottom:5px;">Amount (Min {MIN_PAYOUT_TZS:,.0f} TZS)</label>
                                <input type="number" name="amount" min="{int(MIN_PAYOUT_TZS)}" max="{int(summary['available'])}" step="100" value="{int(summary['available']) if summary['available'] >= MIN_PAYOUT_TZS else ''}" required class="wallet-input">
                            </div>
                            <button type="submit" style="background:linear-gradient(135deg, #16a34a, #15803d); color:white; border:none; padding:12px 18px; border-radius:9px; font-weight:800; font-size:14px; cursor:pointer; box-shadow:0 4px 12px rgba(22,163,74,0.25);">
                                Withdraw Now
                            </button>
                        </form>
                    </div>

                    <div style="background:white; border-radius:16px; box-shadow:0 8px 24px rgba(15,23,42,0.06); border:1px solid #e2e8f0; overflow:hidden;">
                        <div style="padding:18px 22px; border-bottom:1px solid #e2e8f0;">
                            <h3 style="margin:0; color:#0f172a; font-size:16px;">🧾 Withdrawal History</h3>
                            <small style="color:#64748b;">Orodha ya maombi yote ya kutoa pesa na hali zake</small>
                        </div>
                        <div style="overflow-x:auto;">
                            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                                <thead>
                                    <tr style="background:#0f172a; color:#f8fafc; font-size:12px; text-transform:uppercase; letter-spacing:0.4px;">
                                        <th style="padding:12px 14px;">S/N</th>
                                        <th style="padding:12px 14px;">Date</th>
                                        <th style="padding:12px 14px;">Destination</th>
                                        <th style="padding:12px 14px;">Amount</th>
                                        <th style="padding:12px 14px;">Status</th>
                                        <th style="padding:12px 14px;">Receipt / Note</th>
                                    </tr>
                                </thead>
                                <tbody>{rows}</tbody>
                            </table>
                        </div>
                    </div>

                </div>
                {FOOTER}
            </body>
            </html>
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
                    <input type="text" name="tx_reference" placeholder="M-Pesa / Tigo Ref" required style="padding:6px 8px; border:1px solid #cbd5e1; border-radius:6px; font-size:12px; width:135px;">
                    <button type="submit" name="decision" value="Paid" style="background:#16a34a; color:white; border:none; padding:6px 11px; border-radius:6px; font-weight:700; cursor:pointer; font-size:12px;">✓ Mark Paid</button>
                    <button type="submit" name="decision" value="Rejected" formnovalidate style="background:#dc2626; color:white; border:none; padding:6px 11px; border-radius:6px; font-weight:700; cursor:pointer; font-size:12px;">Reject</button>
                </form>
                """
            else:
                color = "#166534" if r.status == "Paid" else "#991b1b"
                action_cell = f"<strong style='color:{color};'>{r.status}</strong> <small style='color:#64748b;'>({r.tx_reference or r.admin_note or ''})</small>"

            rows += f"""
            <tr style="border-bottom:1px solid #f1f5f9;">
                <td style="padding:11px 12px;">{idx}</td>
                <td style="padding:11px 12px;">{dt}</td>
                <td style="padding:11px 12px;"><strong>{str(r.recipient_name or '').replace('<', '&lt;')}</strong><br><small style="color:#64748b;">{role_tag}</small></td>
                <td style="padding:11px 12px;">{str(r.network or '').replace('<', '&lt;')}<br><strong>{str(r.phone_number or '').replace('<', '&lt;')}</strong></td>
                <td style="padding:11px 12px; font-weight:800; color:#0f172a;">TZS {r.amount:,.0f}</td>
                <td style="padding:11px 12px;">{action_cell}</td>
            </tr>
            """
        if not rows:
            rows = "<tr><td colspan='6' style='padding:20px; text-align:center; color:#94a3b8;'>No payout requests yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>Executive Payout Settlement Desk — Gophigo</title>
                <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700;800&display=swap" rel="stylesheet">
            </head>
            <body style="font-family:'Poppins', Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
                {get_navbar(request)}
                <div style="max-width:1100px; margin:28px auto; padding:0 16px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#0f172a; font-size:24px;">🏦 Executive Payout Settlement Desk</h1>
                            <p style="margin:4px 0 0; color:#64748b;">Pending Liability: <strong>TZS {pending_total:,.0f}</strong> • Settled Total: <strong>TZS {paid_total:,.0f}</strong></p>
                        </div>
                        <a href="/admin" style="background:#0f172a; color:white; padding:10px 18px; border-radius:8px; text-decoration:none; font-weight:700;">← Back to Admin Center</a>
                    </div>

                    <div style="background:white; border-radius:16px; box-shadow:0 8px 24px rgba(15,23,42,0.06); border:1px solid #e2e8f0; overflow-x:auto;">
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <thead>
                                <tr style="background:#0f172a; color:#f8fafc; font-size:12px; text-transform:uppercase;">
                                    <th style="padding:12px;">S/N</th>
                                    <th style="padding:12px;">Requested</th>
                                    <th style="padding:12px;">Partner / Affiliate</th>
                                    <th style="padding:12px;">Mobile Money</th>
                                    <th style="padding:12px;">Amount</th>
                                    <th style="padding:12px;">Settlement Action</th>
                                </tr>
                            </thead>
                            <tbody>{rows}</tbody>
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body>
            </html>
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
