from html import escape
from urllib.parse import quote
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Customer, Product, Purchase
from security import get_signed_cookie

router = APIRouter()

BASE_URL = "https://www.gophigo.co.tz"


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


@router.get("/r/{ref_id}")
def referral_short_redirect(ref_id: int, next: str = "/"):
    target = next if next.startswith("/") else "/"
    response = RedirectResponse(url=target, status_code=302)
    response.set_cookie(
        key="gophigo_ref",
        value=str(ref_id),
        max_age=30 * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/affiliate", response_class=HTMLResponse)
def customer_affiliate_hub(request: Request):
    get_navbar, FOOTER = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login?next=/affiliate", status_code=303)

    with Session(engine) as session:
        customer = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        if not customer:
            return RedirectResponse(url="/customer-login", status_code=303)

        referred_sales = session.exec(
            select(Purchase)
            .where(Purchase.referrer_id == customer.id)
            .order_by(Purchase.id.desc())
        ).all()

        paid_referrals = [
            p for p in referred_sales
            if str(getattr(p, "status", "") or "").lower() in ["paid", "completed", "success"]
        ]
        total_earned = sum(float(p.referral_commission or 0.0) for p in paid_referrals)

        products = session.exec(
            select(Product)
            .where(Product.status == "Approved", Product.is_hidden == False)
            .order_by(Product.id.desc())
        ).all()

        store_ref_link = f"{BASE_URL}/?ref={customer.id}"
        wa_store_msg = quote(
            f"Nunua vitabu, tiketi za matukio, na hoteli Tanzania kupitia Gophigo Store: {store_ref_link}"
        )

        product_rows = ""
        for p in products:
            dest_path = f"/hotel/{p.id}" if p.category == "Hotel" else f"/checkout-product/{p.id}"
            item_link = f"{BASE_URL}{dest_path}?ref={customer.id}"
            price_val = float(p.price or 0.0)
            est_comm = price_val * 0.10
            wa_text = quote(
                f"Angalia {p.title} ({price_val:,.0f} TZS) kwenye Gophigo Store: {item_link}"
            )
            product_rows += f"""
            <tr>
                <td style="padding:11px; border-bottom:1px solid #eee;">
                    <strong>{escape(p.title)}</strong><br>
                    <small style="color:#7f8c8d;">{escape(p.category)} • {price_val:,.0f} TZS</small>
                </td>
                <td style="padding:11px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">
                    +{est_comm:,.0f} TZS
                </td>
                <td style="padding:11px; border-bottom:1px solid #eee;">
                    <div style="display:flex; gap:8px; flex-wrap:wrap;">
                        <button type="button" onclick="copyRef('{item_link}', this)" style="background:#2c3e50; color:white; border:none; padding:7px 12px; border-radius:6px; cursor:pointer; font-size:12.5px; font-weight:600;">📋 Copy Link</button>
                        <a href="https://wa.me/?text={wa_text}" target="_blank" style="background:#25D366; color:white; padding:7px 12px; border-radius:6px; text-decoration:none; font-size:12.5px; font-weight:600;">💬 WhatsApp</a>
                    </div>
                </td>
            </tr>
            """

        if not product_rows:
            product_rows = "<tr><td colspan='3' style='padding:18px; text-align:center; color:#7f8c8d;'>No active listings available to promote yet.</td></tr>"

        history_rows = ""
        for r in paid_referrals[:15]:
            dt_str = r.created_at.strftime("%d %b %Y") if r.created_at else ""
            history_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{dt_str}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{escape(r.book_title)}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{float(r.amount_paid or 0):,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">+{float(r.referral_commission or 0):,.0f} TZS</td>
            </tr>
            """
        if not history_rows:
            history_rows = "<tr><td colspan='4' style='padding:18px; text-align:center; color:#7f8c8d;'>No referred purchases yet. Share your link on WhatsApp to earn your first commission!</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Affiliate Hub — Earn with Gophigo</title></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:980px; margin:28px auto; padding:0 15px;">
                    <div style="background:linear-gradient(135deg, #1e272e, #2c3e50); color:white; padding:26px; border-radius:14px; margin-bottom:22px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:16px;">
                        <div>
                            <span style="background:#f1c40f; color:#1e272e; padding:3px 10px; border-radius:20px; font-size:11.5px; font-weight:800;">GOPHIGO AFFILIATE PROGRAM</span>
                            <h1 style="margin:8px 0 4px; font-size:24px;">🤝 Share Links &amp; Earn Instant Commission</h1>
                            <p style="margin:0; color:#d0d7de; font-size:13.5px;">Share any book, event ticket, or hotel link. When friends buy within 30 days, your commission lands automatically in your Wallet.</p>
                        </div>
                        <a href="/payouts" style="background:#2ecc71; color:white; padding:11px 18px; border-radius:8px; text-decoration:none; font-weight:bold; font-size:13.5px;">💸 Withdraw Earnings</a>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:14px; margin-bottom:22px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Successful Referrals</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{len(paid_referrals)} Sale(s)</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Affiliate Commission</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{total_earned:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:22px;">
                        <h3 style="margin:0 0 8px; color:#2c3e50;">🔗 Your Master Store Referral Link</h3>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <input type="text" readonly value="{store_ref_link}" style="flex:1; min-width:240px; padding:10px 12px; border:1px solid #ddd; border-radius:6px; background:#f8f9fa; font-family:monospace; font-size:13px;">
                            <button type="button" onclick="copyRef('{store_ref_link}', this)" style="background:#3498db; color:white; border:none; padding:10px 16px; border-radius:6px; font-weight:bold; cursor:pointer;">📋 Copy Store Link</button>
                            <a href="https://wa.me/?text={wa_store_msg}" target="_blank" style="background:#25D366; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold;">💬 Share on WhatsApp</a>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:22px; overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Promote Specific Books, Events &amp; Hotels</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Listing</th>
                                <th style="padding:10px;">Est. Commission</th>
                                <th style="padding:10px;">Share Actions</th>
                            </tr>
                            {product_rows}
                        </table>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Recent Referred Sales</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Date</th>
                                <th style="padding:10px;">Item Purchased</th>
                                <th style="padding:10px;">Sale Amount</th>
                                <th style="padding:10px;">Your Commission</th>
                            </tr>
                            {history_rows}
                        </table>
                    </div>
                </div>
                <script>
                    function copyRef(url, btn) {{
                        navigator.clipboard.writeText(url);
                        const orig = btn.innerText;
                        btn.innerText = "✅ Copied!";
                        setTimeout(() => {{ btn.innerText = orig; }}, 2200);
                    }}
                </script>
                {FOOTER}
            </body></html>
            """
        )
