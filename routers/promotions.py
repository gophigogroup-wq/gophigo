from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Product, PromoCode
from security import get_signed_cookie

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


@router.get("/promotions", response_class=HTMLResponse)
def promotions_manager_page(request: Request, msg: str = None, err: str = None):
    get_navbar, FOOTER = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        products = session.exec(select(Product).where(Product.author_id == author.id)).all()
        prod_map = {p.id: p.title for p in products}
        promos = session.exec(
            select(PromoCode).where(PromoCode.author_id == author.id).order_by(PromoCode.id.desc())
        ).all()

        banner = ""
        if msg:
            banner = f"<div style='background:#d4edda; color:#155724; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:600;'>✅ {msg}</div>"
        elif err:
            banner = f"<div style='background:#fdecea; color:#c0392b; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:600;'>⚠️ {err}</div>"

        product_options = '<option value="0">All My Listings (Storewide)</option>'
        for p in products:
            product_options += f'<option value="{p.id}">{p.title} ({p.category})</option>'

        rows = ""
        for idx, pr in enumerate(promos, start=1):
            scope = prod_map.get(pr.product_id, "All My Listings") if pr.product_id else "All My Listings"
            status_badge = (
                "<span style='background:#d4edda; color:#155724; padding:3px 10px; border-radius:20px; font-size:12px; font-weight:bold;'>Active</span>"
                if pr.is_active and pr.used_count < pr.max_uses
                else "<span style='background:#fdecea; color:#c0392b; padding:3px 10px; border-radius:20px; font-size:12px; font-weight:bold;'>Paused / Full</span>"
            )
            toggle_label = "Pause" if pr.is_active else "Activate"
            toggle_color = "#f39c12" if pr.is_active else "#2ecc71"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong style="font-family:monospace; font-size:14px; color:#2c3e50;">{pr.code}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{pr.discount_percent:.0f}% OFF</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{scope}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{pr.used_count} / {pr.max_uses}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{status_badge}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <a href="/promotions/{pr.id}/toggle" style="background:{toggle_color}; color:white; padding:5px 11px; border-radius:5px; text-decoration:none; font-size:12px; font-weight:bold;">{toggle_label}</a>
                </td>
            </tr>
            """
        if not rows:
            rows = "<tr><td colspan='7' style='padding:18px; text-align:center; color:#7f8c8d;'>No promo codes created yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:980px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:18px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">🎟️ Promo Codes &amp; Event Discounts</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d; font-size:13.5px;">Boost ticket, book, media, and room sales with shareable discount coupons.</p>
                        </div>
                        <a href="/author-dashboard" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Dashboard</a>
                    </div>

                    {banner}

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:24px;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Create New Promo Code</h3>
                        <form action="/promotions/create" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:12px; align-items:end;">
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Coupon Code:</label>
                                <input type="text" name="code" placeholder="e.g. SIMBA20" maxlength="20" required style="width:100%; padding:10px; margin-top:5px; text-transform:uppercase; box-sizing:border-box;">
                            </div>
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Discount (%):</label>
                                <input type="number" name="discount_percent" min="5" max="90" value="15" required style="width:100%; padding:10px; margin-top:5px; box-sizing:border-box;">
                            </div>
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Max Redemptions:</label>
                                <input type="number" name="max_uses" min="1" max="5000" value="50" required style="width:100%; padding:10px; margin-top:5px; box-sizing:border-box;">
                            </div>
                            <div>
                                <label style="font-size:12.5px; font-weight:bold;">Applies To:</label>
                                <select name="product_id" style="width:100%; padding:10px; margin-top:5px; box-sizing:border-box;">
                                    {product_options}
                                </select>
                            </div>
                            <button type="submit" style="background:#2ecc71; color:white; border:none; padding:11px 16px; border-radius:6px; font-weight:bold; cursor:pointer;">+ Create Code</button>
                        </form>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Your Active &amp; Past Coupons</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">S/N</th>
                                <th style="padding:10px;">Code</th>
                                <th style="padding:10px;">Discount</th>
                                <th style="padding:10px;">Target Listing</th>
                                <th style="padding:10px;">Used</th>
                                <th style="padding:10px;">Status</th>
                                <th style="padding:10px;">Control</th>
                            </tr>
                            {rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.post("/promotions/create")
def create_promo_code(
    request: Request,
    code: str = Form(...),
    discount_percent: float = Form(...),
    max_uses: int = Form(50),
    product_id: int = Form(0),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    clean_code = "".join(ch for ch in code.strip().upper() if ch.isalnum())
    if len(clean_code) < 3:
        return RedirectResponse(url="/promotions?err=Code+must+be+at+least+3+letters+or+numbers", status_code=303)

    pct = max(5.0, min(90.0, float(discount_percent)))
    uses = max(1, int(max_uses))

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        exists = session.exec(select(PromoCode).where(PromoCode.code == clean_code)).first()
        if exists:
            return RedirectResponse(url=f"/promotions?err=Code+{clean_code}+is+already+taken", status_code=303)

        target_pid = product_id if product_id > 0 else None
        session.add(
            PromoCode(
                author_id=author.id,
                product_id=target_pid,
                code=clean_code,
                discount_percent=pct,
                max_uses=uses,
                used_count=0,
                is_active=True,
            )
        )
        session.commit()

    return RedirectResponse(url=f"/promotions?msg=Promo+code+{clean_code}+created", status_code=303)


@router.get("/promotions/{promo_id}/toggle")
def toggle_promo_code(request: Request, promo_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        pr = session.get(PromoCode, promo_id)
        if author and pr and pr.author_id == author.id:
            pr.is_active = not pr.is_active
            session.add(pr)
            session.commit()

    return RedirectResponse(url="/promotions", status_code=303)


@router.get("/api/validate-promo")
def validate_promo_api(product_id: int, code: str):
    clean_code = code.strip().upper()
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if not product:
            return JSONResponse({"valid": False, "message": "Product not found"}, status_code=404)

        promo = session.exec(select(PromoCode).where(PromoCode.code == clean_code)).first()
        if (
            not promo
            or not promo.is_active
            or promo.author_id != product.author_id
            or promo.used_count >= promo.max_uses
            or (promo.product_id and promo.product_id != product.id)
        ):
            return JSONResponse({"valid": False, "message": "Invalid or expired promo code"})

        original = float(product.price or 0.0)
        discounted = round(original * (1.0 - (promo.discount_percent / 100.0)), 2)
        return JSONResponse(
            {
                "valid": True,
                "code": promo.code,
                "discount_percent": promo.discount_percent,
                "original_price": original,
                "discounted_price": discounted,
            }
        )
