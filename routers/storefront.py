from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Product

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


@router.get("/partner/{reg_no}", response_class=HTMLResponse)
def partner_storefront_page(request: Request, reg_no: str):
    get_navbar, FOOTER = _shared_ui()
    clean_reg = reg_no.strip().upper()

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.author_reg_no == clean_reg)).first()
        if not author and clean_reg.isdigit():
            author = session.get(Author, int(clean_reg))

        if not author:
                 return HTMLResponse(
                content=f"""
                <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                    {get_navbar(request)}
                    <div style="text-align:center; padding:80px 15px;">
                        <h2 style="color:#2c3e50;">Partner Storefront Not Found</h2>
                        <p style="color:#7f8c8d;">Check the partner registration number and try again.</p>
                        <a href="/" style="background:#3498db; color:white; padding:11px 22px; text-decoration:none; border-radius:6px; font-weight:bold;">Browse Gophigo Store</a>
                    </div>
                    {FOOTER}
                </body></html>
                """,
                status_code=404,
            )

        products = session.exec(
            select(Product)
            .where(
                Product.author_id == author.id,
                Product.status == "Approved",
                Product.is_hidden == False,
            )
            .order_by(Product.id.desc())
        ).all()

        is_verified = str(getattr(author, "kyc_status", "") or "").lower() == "verified"
        kyc_badge = (
            "<span style='background:#d4edda; color:#155724; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:700;'>✓ KYC Verified Partner</span>"
            if is_verified
            else "<span style='background:rgba(255,255,255,0.16); color:#f1c40f; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:600;'>Registered Gophigo Partner</span>"
        )

        store_url = f"https://www.gophigo.co.tz/partner/{author.author_reg_no or author.id}"

        cards_html = ""
        for p in products:
            cover = p.cover_image or author.cover_image or "https://via.placeholder.com/240x320?text=Gophigo"
            price_val = float(p.price or 0.0)
            price_label = "FREE" if price_val <= 0 else f"{price_val:,.0f} TZS"
            action_url = f"/hotel/{p.id}" if p.category == "Hotel" else f"/checkout-product/{p.id}"
            btn_text = "View Rooms & Book" if p.category == "Hotel" else ("Get Ticket" if p.category == "Ticket" else "View & Buy")
            loc_tag = f"<div style='font-size:12px; color:#7f8c8d; margin-top:4px;'>📍 {p.region}</div>" if p.region else ""

            cards_html += f"""
            <div style="background:white; border-radius:12px; overflow:hidden; box-shadow:0 4px 14px rgba(0,0,0,0.06); display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    <div style="background:#f8f9fa; height:210px; display:flex; align-items:center; justify-content:center; padding:12px;">
                        <img src="{cover}" alt="{p.title}" style="max-height:190px; max-width:100%; object-fit:contain; border-radius:6px;">
                    </div>
                    <div style="padding:16px;">
                        <span style="background:#eef7ff; color:#1d6fa5; padding:3px 9px; border-radius:4px; font-size:11.5px; font-weight:700;">{p.category}</span>
                        <h3 style="margin:8px 0 4px; font-size:16px; color:#2c3e50; line-height:1.35;">{p.title}</h3>
                        {loc_tag}
                        <p style="margin:10px 0 0; font-size:17px; font-weight:700; color:#2ecc71;">{price_label}</p>
                    </div>
                </div>
                <div style="padding:0 16px 16px;">
                    <a href="{action_url}" style="display:block; text-align:center; background:#2c3e50; color:white; padding:10px; border-radius:7px; text-decoration:none; font-weight:600; font-size:13.5px;">{btn_text}</a>
                </div>
            </div>
            """

        if not cards_html:
            cards_html = """
            <div style="grid-column:1/-1; background:white; padding:40px 20px; border-radius:12px; text-align:center; color:#7f8c8d;">
                No published listings available in this partner storefront yet.
            </div>
            """

    og_image = (
            (products[0].cover_image if products and products[0].cover_image else None)
            or author.cover_image
            or "https://www.gophigo.co.tz/static/logo.png"
        )
        og_desc = f"Explore {len(products)} official book(s), ticket(s), media, and stays from {author.fullname} on Gophigo Store."

        return HTMLResponse(
            content=f"""
            <html>
            <head>
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{author.fullname} — Official Storefront | Gophigo</title>
                <meta name="description" content="{og_desc}">
                <meta property="og:type" content="website">
                <meta property="og:site_name" content="Gophigo Store">
                <meta property="og:title" content="{author.fullname} — Official Storefront">
                <meta property="og:description" content="{og_desc}">
                <meta property="og:image" content="{og_image}">
                <meta property="og:url" content="{store_url}">
                <meta name="twitter:card" content="summary_large_image">
                <meta name="twitter:title" content="{author.fullname} — Official Storefront">
                <meta name="twitter:description" content="{og_desc}">
                <meta name="twitter:image" content="{og_image}">
            </head>
            
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{author.fullname} — Official Storefront | Gophigo</title>
            </head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1120px; margin:28px auto; padding:0 15px;">
                    <div style="background:linear-gradient(135deg, #1a252f, #2c3e50); color:white; padding:28px 26px; border-radius:14px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:16px; margin-bottom:26px; box-shadow:0 6px 18px rgba(0,0,0,0.12);">
                        <div>
                            <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:8px;">
                                {kyc_badge}
                                <span style="font-family:monospace; background:rgba(255,255,255,0.12); padding:3px 10px; border-radius:6px; font-size:12.5px;">{author.author_reg_no or f'ID #{author.id}'}</span>
                            </div>
                            <h1 style="margin:0; font-size:26px;">{author.fullname}</h1>
                            <p style="margin:6px 0 0; color:#d0d7de; font-size:14px;">Official Gophigo Creator &amp; Partner Catalog • <strong>{len(products)}</strong> Published Listing(s)</p>
                        </div>
                        <div>
                            <button onclick="copyPartnerLink()" id="copyBtn" style="background:#2ecc71; color:white; border:none; padding:11px 18px; border-radius:8px; font-weight:700; cursor:pointer; font-size:13.5px;">🔗 Share Storefront Link</button>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(240px, 1fr)); gap:18px;">
                        {cards_html}
                    </div>
                </div>
                <script>
                    function copyPartnerLink() {{
                        navigator.clipboard.writeText("{store_url}");
                        const btn = document.getElementById("copyBtn");
                        btn.innerText = "✅ Link Copied!";
                        setTimeout(() => {{ btn.innerText = "🔗 Share Storefront Link"; }}, 2500);
                    }}
                </script>
                {FOOTER}
            </body>
            </html>
            """
        )
