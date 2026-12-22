from datetime import date, datetime, timedelta
from urllib.parse import quote 
import cloudinary.uploader
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select  

from database import engine
from models import Author, Customer, Product, ProductTrack, Purchase
from security import get_signed_cookie, hash_password, set_signed_cookie

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _shared_ui():
    from fastpai import get_navbar, FOOTER, TZ_REGIONS_DISTRICTS
    return get_navbar, FOOTER, TZ_REGIONS_DISTRICTS


def _parse_filter_date(raw_val: str):
    txt = (raw_val or "").strip()
    if not txt:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    return None


def _extract_purchase_date(p):
    created = getattr(p, "created_at", None)
    if isinstance(created, datetime):
        return created.date()
    if isinstance(created, date):
        return created
    if isinstance(created, str) and created.strip():
        return _parse_filter_date(created[:10])
    return None


def _format_purchase_dt(p):
    created = getattr(p, "created_at", None)
    if isinstance(created, datetime):
        return created.strftime("%Y-%m-%d %H:%M")
    if isinstance(created, date):
        return created.strftime("%Y-%m-%d")
    if created:
        return str(created)
    return "-"


@router.get("/author-portal", response_class=HTMLResponse)
def author_portal(request: Request):
    get_navbar, FOOTER, _ = _shared_ui() 
    return (
        '<html><head><meta name="viewport" content="width=device-width, initial-scale=1.0">'
        '<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;700&display=swap" rel="stylesheet">'
        '<style>body { font-family: Poppins, Arial, sans-serif; margin:0; background:#f4f4f4; } '
        '.hero { background: linear-gradient(135deg,#1a252f,#2c3e50); color: white; padding: 90px 20px; text-align: center; } '
        '.btn { padding: 14px 28px; border-radius: 6px; text-decoration: none; font-weight: bold; display: inline-block; margin: 10px; }</style></head>'
        f'<body>{get_navbar(request)}<div class="hero"><h1 style="font-size:38px; margin-bottom:12px;">Become a Gophigo Creator &amp; Partner</h1>'
        '<p style="font-size:18px; max-width:650px; margin:0 auto 25px; color:#ecf0f1;">Publish books, music, movies, event tickets, or list your hotel &amp; restaurant across Tanzania.</p>'
        '<a href="/register" class="btn" style="background:#3498db; color:white;">✍️ Register &amp; Publish</a>'
        '<a href="/login" class="btn" style="background:#2ecc71; color:white;">Creator / Partner Login</a></div>'
        f'{FOOTER}</body></html>'
    )

from fastapi import Form
@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if author_email:
        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if author:
                return RedirectResponse(url="/author-dashboard", status_code=303)

    return HTMLResponse(
        content=f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Partner &amp; Creator Registration — Gophigo</title>
            <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
        </head>
        <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
            {get_navbar(request)}
            <div style="padding:35px 15px;">
                <div style="max-width:520px; margin:auto; background:white; padding:28px; border-radius:14px; box-shadow:0 4px 16px rgba(0,0,0,0.08);">
                    <span style="background:#dcfce7; color:#166534; padding:4px 12px; border-radius:20px; font-size:11.5px; font-weight:bold;">
                        PARTNER &amp; CREATOR ACCOUNT
                    </span>
                    <h2 style="margin:10px 0 4px; color:#2c3e50;">Create Your Partner Account</h2>
                    <p style="color:#7f8c8d; font-size:13px; margin:0 0 18px;">
                        Register once. Once inside your dashboard, you can list Books, Media, Hotels, Restaurants, Event Halls, Buses, or Fun Parks.
                    </p>

                    <form action="/register" method="POST" enctype="multipart/form-data" style="display:grid; gap:12px;">
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">Full Legal Name / Business Name *</label>
                            <input type="text" name="fullname" required placeholder="e.g. Gophigo Group Company Limited" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
                        </div>
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">Email Address *</label>
                            <input type="email" name="email" required placeholder="partner@example.com" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
                        </div>
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">Mobile Money / Phone Number (e.g. 0712...) *</label>
                        <div>
    <label style="font-size:12.5px; font-weight:bold;">Payout Destination Type (Njia ya Mgao) *</label>
    <select id="payout_method" name="payout_method" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px; background:white;">
        <option value="Mobile Money">Mobile Money (Simu — M-Pesa / Mixx / Airtel)</option>
        <option value="Lipa Namba">Lipa Namba (Merchant / Till Number)</option>
        <option value="Bank Account">Bank Account (Akaunti ya Benki)</option>
    </select>
</div>
<div>
    <label id="payout_account_label" style="font-size:12.5px; font-weight:bold;">Payout Number / Lipa Namba / Account Number *</label>
    <input type="text" id="payout_account" name="payout_account" required placeholder="Mfano: 0712345678, Lipa Namba, au Namba ya Akaunti" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
</div>
<div>
    <label style="font-size:12.5px; font-weight:bold;">Account / Lipa Namba Holder Name *</label>
    <input type="text" id="payout_account_name" name="payout_account_name" required placeholder="Jina la mmiliki wa Lipa Namba / Akaunti / Simu" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
</div>
<div>
    <label style="font-size:12.5px; font-weight:bold;">Payout Destination Type (Njia ya Mgao) *</label>
    <select name="payout_method" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px; background:white;">
        <option value="Mobile Money">Mobile Money (Simu — M-Pesa / Mixx / Airtel)</option>
        <option value="Lipa Namba">Lipa Namba (Merchant / Till Number)</option>
        <option value="Bank Account">Bank Account (Akaunti ya Benki)</option>
    </select>
</div>
<div>
    <label style="font-size:12.5px; font-weight:bold;">Payout Number / Lipa Namba / Account Number *</label>
    <input type="text" name="payout_account" required placeholder="Mfano: 0712345678, Lipa Namba, au Namba ya Akaunti" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
</div>
<div>
    <label style="font-size:12.5px; font-weight:bold;">Account / Lipa Namba Holder Name *</label>
    <input type="text" name="payout_account_name" required placeholder="Jina la mmiliki wa Lipa Namba / Akaunti / Simu" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
</div>
function syncPayout() {
    if (m.value === "Lipa Namba") {
        l.textContent = "Lipa Namba (Merchant / Till Number) *";
        i.placeholder = "Weka Lipa Namba yako";
        } else if (m.value === "Bank Account") {
            l.textContent = "Bank Account Number *";
            i.placeholder = "Weka namba ya akaunti ya benki";
        } else {
            l.textContent = "Mobile Money Number for Payouts *";
            i.placeholder = "Mfano: 0712345678";
        }
    }
    m.addEventListener("change", syncPayout);
    syncPayout();
})();
</script>
                            <input type="tel" name="phone_number" required placeholder="0712345678" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
                        </div>
                        <div>
    <label style="font-size:12.5px; font-weight:bold;">Payout Destination Type (Njia ya Mgao) *</label>
    <select name="payout_method" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px; background:white;">
        <option value="Mobile Money">Mobile Money (Simu — M-Pesa / Mixx / Airtel)</option>
        <option value="Lipa Namba">Lipa Namba (Merchant / Till Number)</option>
        <option value="Bank Account">Bank Account (Akaunti ya Benki)</option>
    </select>
</div>
<div>
    <label style="font-size:12.5px; font-weight:bold;">Payout Number / Lipa Namba / Account Number *</label>
    <input type="text" name="payout_account" required placeholder="Mfano: 0712345678, Lipa Namba, au Namba ya Akaunti" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
</div>
<div>
    <label style="font-size:12.5px; font-weight:bold;">Account / Lipa Namba Holder Name *</label>
    <input type="text" name="payout_account_name" required placeholder="Jina la mmiliki wa Lipa Namba / Akaunti / Simu" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
</div>
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">Create Password *</label>
                            <input type="password" name="password" required minlength="6" placeholder="Minimum 6 characters" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
                        </div>

                        <hr style="border:none; border-top:1px solid #e2e8f0; margin:6px 0;">
                        <strong style="font-size:13.5px; color:#2c3e50;">Partner Verification (KYC)</strong>

                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">NIDA National ID Number (20 digits) *</label>
                            <input type="text" name="nida_number" required placeholder="19900101..." style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
                        </div>
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">Upload NIDA ID / Passport *</label>
                            <input type="file" name="nida_doc" accept="image/*,.pdf" required style="width:100%; font-size:13px; margin-top:4px;">
                        </div>
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">TRA TIN Number (Optional)</label>
                            <input type="text" name="tin_number" placeholder="123-456-789" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box; margin-top:4px;">
                        </div>
                        <div>
                            <label style="font-size:12.5px; font-weight:bold;">Upload TIN Certificate (Optional)</label>
                            <input type="file" name="tin_doc" accept="image/*,.pdf" style="width:100%; font-size:13px; margin-top:4px;">
                        </div>

                        <label style="font-size:12.5px; color:#334155; display:flex; align-items:flex-start; gap:8px; margin-top:4px;">
                            <input type="checkbox" name="agree_terms" value="yes" required style="margin-top:3px;">
                            <span>I confirm that all registration details and KYC documents are authentic and I agree to Gophigo Partner Terms.</span>
                        </label>

                        <button type="submit" style="background:#27ae60; color:white; border:none; padding:13px; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer; margin-top:6px;">
                            🚀 Complete Registration &amp; Open Dashboard
                        </button>
                    </form>

                    <p style="text-align:center; margin-top:16px; font-size:13.5px;">
                        Already have a partner account? <a href="/login" style="color:#3498db; font-weight:bold; text-decoration:none;">Sign In</a>
                    </p>
                </div>
            </div>
            {FOOTER}
        </body>
        </html>
        """
    )


@router.post("/register", response_class=HTMLResponse)
def process_registration(
    request: Request,
    fullname: str = Form(...),
    email: str = Form(...),
    phone_number: str = Form(...),
    password: str = Form(...),
    payout_method: str = Form("Mobile Money"),
    payout_account: str = Form(None),
    payout_account_name: str = Form(None),
    nida_number: str = Form(...),
    tin_number: str = Form(None),
    nida_doc: UploadFile = File(...),
    tin_doc: UploadFile = File(None),
    agree_terms: str = Form(None),
):
    get_navbar, FOOTER, _ = _shared_ui()
    if not agree_terms:
        return HTMLResponse(
            content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Agreement Required</h2><p>You must agree to the Partner Terms.</p><a href='/register'>Go Back</a></div>{FOOTER}",
            status_code=400,
        )

    clean_email = email.strip().lower()
    if not phone_number or not nida_number or not (nida_doc and nida_doc.filename):
        return HTMLResponse(
            content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Missing KYC Details</h2><p>Phone number, NIDA number, and NIDA document are mandatory.</p><a href='/register'>Go Back</a></div>{FOOTER}",
            status_code=400,
        )

    current_year = datetime.now().year
    with Session(engine) as session:
        existing = session.exec(select(Author).where(Author.email == clean_email)).first()
        if existing:
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Email Already Registered</h2><p>Please sign in to manage your dashboard.</p><a href='/login'>Login here</a></div>{FOOTER}",
                status_code=400,
            )

        nida_url = cloudinary.uploader.upload(nida_doc.file, folder="gophigo_kyc", resource_type="auto").get("secure_url")
        tin_url = (
            cloudinary.uploader.upload(tin_doc.file, folder="gophigo_kyc", resource_type="auto").get("secure_url")
            if (tin_doc and tin_doc.filename)
            else None
        )

        total_authors = len(session.exec(select(Author)).all())
        reg_no_display = f"GOP-AUTH-{current_year}-{total_authors + 1:04d}"

        clean_payout_method = (payout_method or "Mobile Money").strip()
        clean_payout_account = (payout_account or phone_number or "").strip()
        clean_payout_name = (payout_account_name or fullname or "").strip().title()

        author = Author(
            fullname=fullname.strip(),
            email=clean_email,
            phone_number=phone_number.strip(),
            payout_method=clean_payout_method,
            payout_account=clean_payout_account,
            payout_account_name=clean_payout_name,
            password=hash_password(password),
            author_reg_no=reg_no_display,
            nida_number=nida_number.strip(),
            nida_doc_url=nida_url,
            tin_number=tin_number.strip() if tin_number else None,
            tin_doc_url=tin_url,
            kyc_status="Pending Verification",
            book_title="General Partner Account",
            book_format="Partner",
            ebook_price=0.0,
            book_id=f"GOP-{current_year}-{total_authors + 1:04d}",
            membership_status="Active",
        )
        session.add(author)
        session.commit()
        session.refresh(author)

        success_html = f"""
        <html>
        <head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
        <body style="font-family:Poppins, Arial, sans-serif; text-align:center; background:#f4f6f9; margin:0;">
            {get_navbar(request)}
            <div style="text-align:center; padding:40px 26px; background:white; border-radius:12px; max-width:520px; margin:40px auto; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
                <h1 style="color:#27ae60; margin-top:0;">🎉 Registration Complete!</h1>
                <p style="margin:8px 0;">Official Partner Registration Number:</p>
                <div style="background:#2c3e50; color:#f1c40f; font-size:22px; font-weight:bold; padding:10px 18px; border-radius:6px; display:inline-block; margin-bottom:15px;">{reg_no_display}</div>
                <p style="color:#475569; font-size:14px;">Your account is now active. Go to your dashboard to add Hotels, Restaurants, Books, Media, Event Halls, Buses, or Fun Parks.</p>
                <br>
                <a href="/author-dashboard" style="background:#3498db; color:white; padding:13px 26px; text-decoration:none; border-radius:8px; font-weight:bold; display:inline-block;">Open My Dashboard →</a>
            </div>
            {FOOTER}
        </body>
        </html>
        """

    response = HTMLResponse(content=success_html)
    set_signed_cookie(response, "author_email", clean_email)
    return response

@router.get("/author-dashboard", response_class=HTMLResponse)
def author_dashboard(request: Request, cat_filter: str = "All", msg: str = "", err: str = ""):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    category_sw_map = {
        "Book": "Kitabu",
        "Shop": "Supermarket / Duka",
        "Car": "Showroom ya Gari",
        "Hardware": "Hardware",
        "Hotel": "Hotel",
        "Apartment": "Apartment",
        "Restaurant": "Mgahawa (Restaurant)",
        "Hall": "Ukumbi (Hall)",
        "Bus": "Basi (Bus)",
        "Fun": "Burudani & Mabwawa",
        "Media": "Media",
        "Ticket": "Tiketi",
        "Newspaper": "Gazeti",
        "Manual": "Mwongozo",
        "Law": "Sheria",
    }

    try:
        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author:
                return RedirectResponse(url="/login", status_code=303)

            all_products = list(
                session.exec(
                    select(Product)
                    .where(Product.author_id == author.id)
                    .order_by(Product.id.desc())
                ).all()
            )

            total_all = len(all_products)
            approved_cnt = sum(
                1 for x in all_products if str(getattr(x, "status", "") or "").strip().lower() == "approved"
            )
            pending_cnt = sum(
                1
                for x in all_products
                if "pending" in str(getattr(x, "status", "") or "").strip().lower()
                or str(getattr(x, "status", "") or "").strip().lower() == "draft"
            )

            filtered_products = all_products
            if cat_filter and cat_filter != "All":
                filtered_products = [
                    x
                    for x in all_products
                    if (getattr(x, "category", None) or "").strip().lower() == cat_filter.strip().lower()
                ]

            membership_st = str(getattr(author, "membership_status", "") or "").strip()
            if membership_st == "Pending":
                pay_html = (
                    '<div style="background:#fff3cd; padding:18px; border-radius:8px; margin-bottom:20px;">'
                    '<h3 style="margin:0 0 8px 0;">Membership Activation Required</h3>'
                    '<a href="/pay-membership" style="background:#e67e22; color:white; padding:10px 18px; border-radius:5px; text-decoration:none; font-weight:bold; display:inline-block;">Activate Membership</a>'
                    "</div>"
                )
            else:
                pay_html = '<div style="background:#d4edda; padding:16px; margin-bottom:20px; border-radius:8px;"><h3 style="margin:0; color:#155724;">Account Status: Active</h3></div>'

            ebook_p = float(getattr(author, "ebook_price", 0) or 0)
            paper_p = float(getattr(author, "paperback_price", 0) or 0)
            price_form = f"""
            <form action="/update-price" method="POST" style="background:#f8f9fa; padding:15px; border-radius:8px; margin-bottom:20px; display:flex; gap:10px; flex-wrap:wrap; align-items:flex-end;">
                <div style="flex:1; min-width:160px;">
                    <label style="font-size:12px; font-weight:bold;">Default Digital Price (TZS):</label>
                    <input type="number" name="ebook_price" value="{ebook_p:.0f}" required style="width:100%; padding:8px; box-sizing:border-box; margin-top:4px;">
                </div>
                <div style="flex:1; min-width:160px;">
                    <label style="font-size:12px; font-weight:bold;">Paperback Price (TZS):</label>
                    <input type="number" name="paperback_price" value="{paper_p:.0f}" required style="width:100%; padding:8px; box-sizing:border-box; margin-top:4px;">
                </div>
                <button type="submit" style="background:#2c3e50; color:white; border:none; padding:9px 16px; border-radius:5px; font-weight:bold; cursor:pointer; white-space:nowrap;">Update Rates</button>
            </form>
            """

            first_code = (
                (getattr(all_products[0], "product_code", None) if all_products else None)
                or getattr(author, "book_id", None)
                or "GOP-2026-0001"
            )
            share_link_form = f"""
            <div style="background:#eef7ff; padding:14px; border-radius:8px; margin-bottom:20px;">
                <strong style="font-size:13px; color:#2c3e50;">Direct Storefront Share Link:</strong><br>
                <code style="display:inline-block; margin-top:5px; background:white; padding:6px 10px; border-radius:4px; font-size:13px;">https://www.gophigo.co.tz/item/{first_code}</code>
            </div>
            """

            base_url = str(request.base_url).rstrip("/")
            table_rows = ""
            for idx, p in enumerate(filtered_products, start=1):
                raw_cat = str(getattr(p, "category", None) or "Item").strip()
                cat_sw = category_sw_map.get(raw_cat, raw_cat)

                raw_status = str(getattr(p, "status", None) or "Pending Approval").strip()
                st_low = raw_status.lower()
                if st_low == "approved":
                    st_label, st_bg, st_fg = "Approved", "#dcfce7", "#166534"
                elif st_low == "rejected":
                    st_label, st_bg, st_fg = "Rejected", "#fee2e2", "#991b1b"
                elif st_low == "draft":
                    st_label, st_bg, st_fg = "Draft", "#e2e8f0", "#334155"
                else:
                    st_label = "Pending Approval" if "pending" in st_low else raw_status
                    st_bg, st_fg = "#fef3c7", "#92400e"

                p_id = getattr(p, "id", None)
                p_code = str(getattr(p, "product_code", None) or "").strip()
                raw_title = getattr(p, "title", None) or getattr(p, "book_title", None) or "Untitled"
                title_safe = str(raw_title).replace("<", "&lt;").replace(">", "&gt;")
                price_val = float(getattr(p, "price", None) or 0)

                if raw_cat == "Shop" and p_id:
                    buy_path = f"/shop/{p_id}"
                elif raw_cat == "Hardware" and p_id:
                    buy_path = f"/hardware/{p_id}"
                elif raw_cat == "Car" and p_id:
                    buy_path = f"/showroom/{p_id}"
                elif raw_cat in ("Hotel", "Apartment") and p_id:
                    buy_path = f"/stays/{p_id}"
                elif raw_cat == "Restaurant" and p_id:
                    buy_path = f"/restaurant/{p_id}"
                elif raw_cat == "Hall" and p_id:
                    buy_path = f"/hall/{p_id}"
                elif raw_cat == "Bus" and p_id:
                    buy_path = f"/bus/{p_id}"
                elif raw_cat == "Fun" and p_id:
                    buy_path = f"/fun/{p_id}"
                elif p_id:
                    buy_path = f"/checkout-product/{p_id}"
                else:
                    buy_path = f"/item/{p_code}" if p_code else "/"

                full_buy_url = f"{base_url}{buy_path}"
                view_manage_path = f"/author-dashboard/manage/{p_id}" if p_id else "/"

                table_rows += f"""
                <tr style="border-bottom:1px solid #e2e8f0;">
                    <td style="padding:10px; font-weight:700; color:#475569; white-space:nowrap;">{idx}</td>
                    <td style="padding:10px;">
                        <strong style="color:#0f172a; font-size:13.5px;">{title_safe}</strong><br>
                        <small style="color:#16a34a; font-weight:700; white-space:nowrap;">TZS {price_val:,.0f}</small>
                    </td>
                    <td style="padding:10px;">
                        <span style="background:#f1f5f9; color:#0f172a; padding:4px 9px; border-radius:6px; font-size:12px; font-weight:700; white-space:nowrap;">{cat_sw}</span>
                    </td>
                    <td style="padding:10px;">
                        <span style="background:{st_bg}; color:{st_fg}; padding:4px 10px; border-radius:999px; font-size:11.5px; font-weight:800; white-space:nowrap;">{st_label}</span>
                    </td>
                    <td style="padding:10px; white-space:nowrap;">
                        <div style="display:inline-flex; gap:6px; align-items:center; flex-wrap:nowrap;">
                            <a href="{buy_path}" target="_blank" style="background:#16a34a; color:white; padding:5px 10px; border-radius:6px; text-decoration:none; font-size:12px; font-weight:700; white-space:nowrap;">Buy Link</a>
                            <button type="button" onclick="copyAuthorDashLink('{full_buy_url}')" style="background:#e2e8f0; color:#0f172a; border:none; padding:5px 9px; border-radius:6px; font-size:11.5px; font-weight:700; cursor:pointer; white-space:nowrap;">Copy</button>
                        </div>
                    </td>
                    <td style="padding:10px; white-space:nowrap;">
                        <a href="{view_manage_path}" style="background:#0f172a; color:#facc15; padding:5px 11px; border-radius:6px; text-decoration:none; font-size:12px; font-weight:700; white-space:nowrap; display:inline-block;">View</a>
                    </td>
                </tr>
                """

            if not table_rows:
                table_rows = '<tr><td colspan="6" style="padding:18px; text-align:center; color:#64748b;">Hakuna bidhaa au huduma katika kategoria hii.</td></tr>'

            cat_options = ['<option value="All">Zote (All Categories)</option>']
            for c_key, c_sw in category_sw_map.items():
                sel = " selected" if cat_filter == c_key else ""
                cat_options.append(f'<option value="{c_key}"{sel}>{c_sw}</option>')

            notice_html = ""
            if msg:
                notice_html = f'<div style="background:#dcfce7; color:#166534; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
            elif err:
                notice_html = f'<div style="background:#fee2e2; color:#991b1b; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

            listings_table_html = f"""
            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-top:20px;">
                {notice_html}
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:10px; margin-bottom:16px;">
                    <div style="background:#f8fafc; padding:12px; border-radius:8px; border-left:4px solid #0f172a;">
                        <div style="font-size:11px; color:#64748b; font-weight:700;">JUMLA YA VYOTE</div>
                        <div style="font-size:20px; font-weight:900;">{total_all}</div>
                    </div>
                    <div style="background:#f0fdf4; padding:12px; border-radius:8px; border-left:4px solid #16a34a;">
                        <div style="font-size:11px; color:#166534; font-weight:700;">APPROVED</div>
                        <div style="font-size:20px; font-weight:900; color:#16a34a;">{approved_cnt}</div>
                    </div>
                    <div style="background:#fffbeb; padding:12px; border-radius:8px; border-left:4px solid #d97706;">
                        <div style="font-size:11px; color:#92400e; font-weight:700;">PENDING / DRAFT</div>
                        <div style="font-size:20px; font-weight:900; color:#d97706;">{pending_cnt}</div>
                    </div>
                </div>

                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px;">
                    <h3 style="margin:0; color:#0f172a;">Orodha ya Bidhaa &amp; Huduma Zako ({len(filtered_products)})</h3>
                    <form method="GET" action="/author-dashboard" style="margin:0;">
                        <select name="cat_filter" onchange="this.form.submit()" style="padding:7px 11px; border:1px solid #cbd5e1; border-radius:7px; background:white; font-size:12.5px; font-weight:600;">
                            {"".join(cat_options)}
                        </select>
                    </form>
                </div>

                <div style="overflow-x:auto;">
                    <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                        <thead>
                            <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                                <th style="padding:10px; white-space:nowrap;">#</th>
                                <th style="padding:10px; white-space:nowrap;">Jina &amp; Bei</th>
                                <th style="padding:10px; white-space:nowrap;">Categories</th>
                                <th style="padding:10px; white-space:nowrap;">Status</th>
                                <th style="padding:10px; white-space:nowrap;">Buy Link</th>
                                <th style="padding:10px; white-space:nowrap;">View</th>
                            </tr>
                        </thead>
                        <tbody>{table_rows}</tbody>
                    </table>
                </div>
            </div>
            <script>
            function copyAuthorDashLink(url) {{
                navigator.clipboard.writeText(url).then(() => {{
                    alert("Link imenakiliwa: " + url);
                }});
            }}
            </script>
            """

            reg_no = getattr(author, "author_reg_no", None) or f"GOP-AUTH-2026-{author.id:04d}"
            kyc_st = str(getattr(author, "kyc_status", "") or "").strip()
            kyc_badge_color = "#2ecc71" if kyc_st == "Verified" else "#e67e22"

            return templates.TemplateResponse(
                request=request,
                name="dashboards/author_dashboard.html",
                context={
                    "navbar": get_navbar(request),
                    "footer": FOOTER,
                    "author": author,
                    "products": filtered_products,
                    "reg_no": reg_no,
                    "kyc_badge_color": kyc_badge_color,
                    "pay_html": pay_html,
                    "price_form": price_form,
                    "share_link_form": share_link_form,
                    "listings_table_html": listings_table_html,
                },
            )
    except Exception as exc:
        err_msg = str(exc).replace("<", "&lt;").replace(">", "&gt;")
        return HTMLResponse(
            f"{get_navbar(request)}<div style='max-width:720px; margin:30px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'>"
            f"<h3>Hitilafu Kwenye Author Dashboard</h3><pre>{err_msg}</pre></div>{FOOTER}",
            status_code=500,
        )


@router.get("/author-dashboard/manage/{product_id}", response_class=HTMLResponse)
def author_manage_listing_view(request: Request, product_id: int, msg: str = ""):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author-dashboard", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        prod = session.get(Product, product_id)
        if not author or not prod or prod.author_id != author.id:
            return HTMLResponse(
                f"{get_navbar(request)}<div style='max-width:600px; margin:40px auto; background:white; padding:24px; border-radius:12px;'><h3>Bidhaa au huduma haikupatikana.</h3><a href='/author-dashboard'>Rudi Author Dashboard</a></div>{FOOTER}",
                status_code=404,
            )

        title_val = str(getattr(prod, "title", None) or "").replace('"', "&quot;")
        price_val = float(getattr(prod, "price", None) or 0)
        cat_val = str(getattr(prod, "category", None) or "Book")
        status_val = str(getattr(prod, "status", None) or "Pending Review")
        desc_val = str(getattr(prod, "description", None) or "").replace("<", "&lt;").replace(">", "&gt;")
        p_code = str(getattr(prod, "product_code", None) or "").strip()
        customer_view_url = f"/item/{p_code}" if p_code else f"/checkout-product/{prod.id}"

        banner = (
            f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
            if msg
            else ""
        )

        cat_choices = [
            "Book", "Shop", "Car", "Hardware", "Hotel", "Apartment",
            "Restaurant", "Hall", "Bus", "Fun", "Media", "Ticket",
        ]
        cat_opts_html = "".join(
            f'<option value="{c}" {"selected" if cat_val == c else ""}>{c}</option>'
            for c in cat_choices
        )

        status_choices = ["Draft", "Pending Review", "Approved", "Rejected"]
        status_opts_html = "".join(
            f'<option value="{s}" {"selected" if status_val == s else ""}>{s}</option>'
            for s in status_choices
        )

        return HTMLResponse(f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Simamia: {title_val} — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
    {get_navbar(request)}
    <div style="max-width:740px; margin:28px auto; padding:0 15px;">
        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06);">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:16px;">
                <div>
                    <h2 style="margin:0;">Hariri au Futa: {title_val}</h2>
                    <small style="color:#64748b;">Code: {p_code or "-"} • Hali ya sasa: <strong>{status_val}</strong></small>
                </div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <a href="{customer_view_url}" target="_blank" style="background:#0f172a; color:#facc15; padding:8px 13px; border-radius:8px; text-decoration:none; font-size:12.5px; font-weight:700;">Ukurasa wa Mteja</a>
                    <a href="/author-dashboard" style="background:#e2e8f0; color:#0f172a; padding:8px 13px; border-radius:8px; text-decoration:none; font-size:12.5px; font-weight:700;">← Rudi Dashboard</a>
                </div>
            </div>

            {banner}

            <form method="POST" action="/author-dashboard/edit/{prod.id}" style="display:grid; gap:14px; margin-bottom:26px; padding-bottom:22px; border-bottom:1px solid #e2e8f0;">
                <div>
                    <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Jina la Bidhaa / Kitabu / Huduma *</label>
                    <input type="text" name="title" value="{title_val}" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                </div>

                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:12px;">
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Bei (TZS) *</label>
                        <input type="number" name="price" value="{price_val:.0f}" min="0" step="50" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                    </div>
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Category</label>
                        <select name="category" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; background:white;">{cat_opts_html}</select>
                    </div>
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Status</label>
                        <select name="status" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; background:white;">{status_opts_html}</select>
                    </div>
                </div>

                <div>
                    <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Maelezo (Description)</label>
                    <textarea name="description" rows="3" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">{desc_val}</textarea>
                </div>

                <button type="submit" style="background:#16a34a; color:white; border:none; padding:12px; border-radius:8px; font-weight:800; font-size:14.5px; cursor:pointer;">
                    Hifadhi Mabadiliko (Edit)
                </button>
            </form>

            <div style="background:#fef2f2; border:1px solid #fecaca; padding:16px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
                <div>
                    <strong style="color:#991b1b; font-size:14px;">Futa Bidhaa / Huduma Hii Kabisa</strong>
                    <div style="font-size:12px; color:#7f1d1d;">Kitendo hiki kitaondoa rekodi hii kwenye orodha yako ya Author Dashboard.</div>
                </div>
                <form method="POST" action="/author-dashboard/delete/{prod.id}" onsubmit="return confirm('Una uhakika unataka kufuta kabisa bidhaa/huduma hii?');" style="margin:0;">
                    <button type="submit" style="background:#dc2626; color:white; border:none; padding:10px 16px; border-radius:8px; font-weight:800; font-size:13px; cursor:pointer;">
                        Futa Kabisa
                    </button>
                </form>
            </div>
        </div>
    </div>
    {FOOTER}
</body>
</html>""")


@router.post("/author-dashboard/edit/{product_id}")
def author_edit_listing_submit(
    request: Request,
    product_id: int,
    title: str = Form(...),
    price: float = Form(...),
    category: str = Form("Book"),
    status: str = Form("Pending Review"),
    description: str = Form(""),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author-dashboard", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        prod = session.get(Product, product_id)
        if not author or not prod or prod.author_id != author.id:
            return RedirectResponse(url="/author-dashboard", status_code=303)

        clean_title = (title or "").strip()
        if clean_title:
            prod.title = clean_title
        prod.price = max(0.0, float(price or 0))
        if (category or "").strip():
            prod.category = category.strip()
        if (status or "").strip():
            prod.status = status.strip()
        prod.description = (description or "").strip() or None
        session.add(prod)
        session.commit()

    return RedirectResponse(
        url=f"/author-dashboard/manage/{product_id}?msg={quote('Mabadiliko yamehifadhiwa vizuri!')}",
        status_code=303,
    )


@router.post("/author-dashboard/delete/{product_id}")
def author_delete_listing_submit(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author-dashboard", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        prod = session.get(Product, product_id)
        if author and prod and prod.author_id == author.id:
            deleted_title = str(getattr(prod, "title", None) or "Item")
            session.delete(prod)
            session.commit()
            return RedirectResponse(
                url=f"/author-dashboard?msg={quote(f'\"{deleted_title}\" imefutwa kwenye orodha yako.')}",
                status_code=303,
            )

    return RedirectResponse(url="/author-dashboard", status_code=303)


@router.get("/pay-membership")
def pay_membership(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if author:
            author.membership_status = "Active"
            session.add(author)
            session.commit()
    return RedirectResponse(url="/author-dashboard", status_code=303)


@router.post("/update-price")
def update_price(request: Request, ebook_price: float = Form(...), paperback_price: float = Form(...)):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if author:
            author.ebook_price = ebook_price
            author.paperback_price = paperback_price
            session.add(author)
            session.commit()

    return RedirectResponse(url="/author-dashboard", status_code=303)


@router.get("/author-reports", response_class=HTMLResponse)
def author_reports(
    request: Request,
    period: str = "all",
    start_date: str = "",
    end_date: str = "",
):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    try:
        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author:
                return RedirectResponse(url="/login", status_code=303)

            all_purchases = list(session.exec(select(Purchase).where(Purchase.author_id == author.id)).all())
            today_d = datetime.utcnow().date()
            week_start_d = today_d - timedelta(days=7)
            month_start_d = today_d - timedelta(days=30)

            custom_from = _parse_filter_date(start_date)
            custom_to = _parse_filter_date(end_date)
            use_custom = bool(custom_from or custom_to)

            clean_period = (period or "all").strip().lower()
            if clean_period not in ("today", "week", "month", "year", "all", "custom"):
                clean_period = "all"

            purchases = []
            for p in all_purchases:
                st = str(getattr(p, "status", "") or "").strip().lower()
                if st not in ("paid", "completed", "success", "succeeded"):
                    continue

                created_d = _extract_purchase_date(p)

                if use_custom or clean_period == "custom":
                    if not created_d:
                        continue
                    if custom_from and created_d < custom_from:
                        continue
                    if custom_to and created_d > custom_to:
                        continue
                elif clean_period == "today":
                    if not created_d or created_d != today_d:
                        continue
                elif clean_period == "week":
                    if not created_d or created_d < week_start_d:
                        continue
                elif clean_period == "month":
                    if not created_d or created_d < month_start_d:
                        continue
                elif clean_period == "year":
                    if not created_d or created_d.year != today_d.year:
                        continue

                purchases.append(p)

            total_sales = len(purchases)
            total_gross = 0.0
            total_earnings = 0.0
            rows = ""

            for p in reversed(purchases):
                amt_raw = getattr(p, "amount_paid", 0)
                try:
                    amt = float(amt_raw or 0)
                except (TypeError, ValueError):
                    amt = 0.0

                if amt <= 0:
                    fmt_b = str(getattr(p, "format_bought", "Ebook") or "Ebook").strip().lower()
                    try:
                        eb_p = float(getattr(author, "ebook_price", 0) or 0)
                        pb_p = float(getattr(author, "paperback_price", 0) or 0)
                    except (TypeError, ValueError):
                        eb_p, pb_p = 0.0, 0.0
                    amt = eb_p if fmt_b == "ebook" else pb_p

                try:
                    ref_comm = float(getattr(p, "referral_commission", 0) or 0)
                except (TypeError, ValueError):
                    ref_comm = 0.0

                royalty = max(0.0, amt - ref_comm) * 0.5
                total_gross += amt
                total_earnings += royalty
                dt = _format_purchase_dt(p)

                item_title = str(getattr(p, "book_title", None) or getattr(p, "title", None) or "Item").replace("<", "&lt;").replace(">", "&gt;")
                cat_txt = str(getattr(p, "format_bought", None) or "Book").replace("<", "&lt;").replace(">", "&gt;")
                st_txt = str(getattr(p, "status", None) or "-").replace("<", "&lt;").replace(">", "&gt;")

                rows += (
                    f"<tr>"
                    f"<td style='padding:9px; border-bottom:1px solid #eee;'>{dt}</td>"
                    f"<td style='padding:9px; border-bottom:1px solid #eee;'>{item_title}</td>"
                    f"<td style='padding:9px; border-bottom:1px solid #eee;'>{cat_txt}</td>"
                    f"<td style='padding:9px; border-bottom:1px solid #eee; font-weight:600;'>TZS {amt:,.0f}</td>"
                    f"<td style='padding:9px; border-bottom:1px solid #eee; font-weight:bold; color:#16a34a;'>TZS {royalty:,.0f}</td>"
                    f"<td style='padding:9px; border-bottom:1px solid #eee;'>{st_txt}</td>"
                    f"</tr>"
                )

            if use_custom or clean_period == "custom":
                from_lbl = custom_from.strftime("%Y-%m-%d") if custom_from else "Mwanzo"
                to_lbl = custom_to.strftime("%Y-%m-%d") if custom_to else "Sasa"
                active_label = f"Tarehe Husika ({from_lbl} → {to_lbl})"
            else:
                active_label = {
                    "today": f"Leo ({today_d.strftime('%Y-%m-%d')})",
                    "week": "Wiki Hii (Siku 7)",
                    "month": "Mwezi Huu (Siku 30)",
                    "year": f"Mwaka Huu ({today_d.year})",
                    "all": "Wakati Wote (All Time)",
                }.get(clean_period, "Wakati Wote")

            def _tab_style(key: str) -> str:
                is_act = (not use_custom and clean_period == key)
                bg = "#16a34a" if is_act else "#64748b"
                return f"background:{bg}; color:white; padding:8px 14px; text-decoration:none; border-radius:6px; font-size:13px; font-weight:700;"

            from_iso = custom_from.strftime("%Y-%m-%d") if custom_from else ""
            to_iso = custom_to.strftime("%Y-%m-%d") if custom_to else ""

            return HTMLResponse(
                content=f"""
                <html>
                <head>
                    <meta name="viewport" content="width=device-width, initial-scale=1.0">
                    <title>Ripoti za Mauzo — Gophigo</title>
                    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
                </head>
                <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
                    {get_navbar(request)}
                    <div style="padding:32px 15px; max-width:1040px; margin:auto;">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px; flex-wrap:wrap; gap:10px;">
                            <div>
                                <h1 style="color:#0f172a; margin:0; font-size:24px;">📊 Ripoti za Mauzo &amp; Mapato</h1>
                                <small style="color:#64748b;">Kipindi kinachoonekana: <strong>{active_label}</strong></small>
                            </div>
                            <a href="/author-dashboard" style="background:#0f172a; color:white; padding:10px 18px; text-decoration:none; border-radius:8px; font-weight:bold; font-size:13px;">← Rudi Dashboard</a>
                        </div>

                        <div style="margin-bottom:14px; display:flex; gap:8px; flex-wrap:wrap;">
                            <a href="/author-reports?period=today" style="{_tab_style('today')}">Siku (Leo)</a>
                            <a href="/author-reports?period=week" style="{_tab_style('week')}">Wiki</a>
                            <a href="/author-reports?period=month" style="{_tab_style('month')}">Mwezi</a>
                            <a href="/author-reports?period=year" style="{_tab_style('year')}">Mwaka</a>
                            <a href="/author-reports?period=all" style="{_tab_style('all')}">Zote (All Time)</a>
                        </div>

                        <form method="GET" action="/author-reports" style="background:white; padding:14px 16px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.05); margin-bottom:20px; display:flex; gap:10px; flex-wrap:wrap; align-items:flex-end;">
                            <input type="hidden" name="period" value="custom">
                            <div>
                                <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Kuanzia Tarehe:</label>
                                <input type="date" name="start_date" value="{from_iso}" style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px; font-size:13px;">
                            </div>
                            <div>
                                <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Hadi Tarehe:</label>
                                <input type="date" name="end_date" value="{to_iso}" style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px; font-size:13px;">
                            </div>
                            <button type="submit" style="background:#2563eb; color:white; border:none; padding:9px 16px; border-radius:7px; font-weight:700; cursor:pointer; font-size:13px;">
                                🔎 Onyesha Ripoti ya Tarehe
                            </button>
                            <a href="/author-reports?period=all" style="background:#e2e8f0; color:#0f172a; padding:9px 14px; border-radius:7px; text-decoration:none; font-weight:700; font-size:13px;">
                                Reset
                            </a>
                        </form>

                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:12px; margin-bottom:20px;">
                            <div style="background:white; padding:18px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.05); border-left:4px solid #0f172a;">
                                <div style="font-size:11.5px; color:#64748b; font-weight:700;">IDADA YA MAUZO</div>
                                <div style="font-size:22px; font-weight:900; margin-top:4px;">{total_sales}</div>
                            </div>
                            <div style="background:white; padding:18px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.05); border-left:4px solid #2563eb;">
                                <div style="font-size:11.5px; color:#1e40af; font-weight:700;">JUMLA YA MAUZO (GROSS)</div>
                                <div style="font-size:22px; font-weight:900; color:#1e40af; margin-top:4px;">TZS {total_gross:,.0f}</div>
                            </div>
                            <div style="background:white; padding:18px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.05); border-left:4px solid #16a34a;">
                                <div style="font-size:11.5px; color:#166534; font-weight:700;">MGAO WAKO (ROYALTY)</div>
                                <div style="font-size:22px; font-weight:900; color:#16a34a; margin-top:4px;">TZS {total_earnings:,.0f}</div>
                            </div>
                        </div>

                        <div style="background:white; padding:16px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                                <thead>
                                    <tr style="background:#0f172a; color:white;">
                                        <th style="padding:10px;">Tarehe &amp; Saa</th>
                                        <th style="padding:10px;">Bidhaa / Huduma</th>
                                        <th style="padding:10px;">Aina</th>
                                        <th style="padding:10px;">Kiasi</th>
                                        <th style="padding:10px;">Mapato Yako</th>
                                        <th style="padding:10px;">Hali</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {rows or "<tr><td colspan='6' style='padding:18px; text-align:center; color:#64748b;'>Hakuna mauzo yaliyolipwa katika kipindi au tarehe uliyochagua.</td></tr>"}
                                </tbody>
                            </table>
                        </div>
                    </div>
                    {FOOTER}
                </body>
                </html>
                """
            )
    except Exception as exc:
        err_safe = str(exc).replace("<", "&lt;").replace(">", "&gt;")
        return HTMLResponse(
            content=f"{get_navbar(request)}<div style='max-width:720px; margin:30px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu Kwenye Ripoti</h3><pre>{err_safe}</pre></div>{FOOTER}",
            status_code=500,
        )


@router.get("/manage-tracks/{product_id}", response_class=HTMLResponse)
def manage_tracks_page(request: Request, product_id: int):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        p = session.get(Product, product_id)
        if not p or not author or p.author_id != author.id:
            return HTMLResponse(content="<h1>Unauthorized</h1>", status_code=403)

        tracks = session.exec(
            select(ProductTrack).where(ProductTrack.product_id == p.id).order_by(ProductTrack.track_number)
        ).all()
        rows = "".join(
            f"<tr><td style='padding:9px;'>{t.track_number}</td><td style='padding:9px;'>{t.track_title}</td><td style='padding:9px;'>{t.duration or '-'}</td></tr>"
            for t in tracks
        )
        if not rows:
            rows = "<tr><td colspan='3' style='padding:12px; color:#777;'>No extra tracks or episodes uploaded yet.</td></tr>"

        return f"""
        <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
            {get_navbar(request)}
            <div style="padding:40px 15px; max-width:650px; margin:auto;">
                <div style="background:white; padding:25px; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
                    <h2 style="margin-top:0; color:#2c3e50;">💿 Album Tracks / Episodes — {p.title}</h2>
                    <form action="/manage-tracks/{p.id}" method="POST" enctype="multipart/form-data" style="background:#f8f9fa; padding:15px; border-radius:8px; margin-bottom:20px;">
                        <input type="number" name="track_number" min="1" required placeholder="Track / Episode Number (e.g. 2)" style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;">
                        <input type="text" name="track_title" required placeholder="Track / Episode Title" style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;">
                        <input type="text" name="duration" placeholder="Duration (e.g. 04:12)" style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;">
                        <input type="file" name="track_file" accept="audio/*,video/*" required style="width:100%; padding:6px 0 12px;">
                        <button type="submit" style="background:#3498db; color:white; border:none; padding:11px; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">+ Upload Track / Episode</button>
                    </form>
                    <table border="1" style="width:100%; border-collapse:collapse; text-align:left;">
                        <tr style="background:#2c3e50; color:white;"><th style="padding:9px;">#</th><th style="padding:9px;">Title</th><th style="padding:9px;">Duration</th></tr>
                        {rows}
                    </table>
                    <br>
                    <a href="/author-dashboard" style="color:#3498db; font-weight:bold; text-decoration:none;">← Back to Dashboard</a>
                </div>
            </div>
            {FOOTER}
        </body></html>
        """


@router.post("/manage-tracks/{product_id}")
def add_product_track(
    request: Request,
    product_id: int,
    track_number: int = Form(...),
    track_title: str = Form(...),
    duration: str = Form(None),
    track_file: UploadFile = File(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        p = session.get(Product, product_id)
        if not p or not author or p.author_id != author.id:
            return HTMLResponse(content="<h1>Unauthorized</h1>", status_code=403)

        uploaded_url = cloudinary.uploader.upload(
            track_file.file, folder="gophigo_media", resource_type="video"
        ).get("secure_url")
        session.add(
            ProductTrack(
                product_id=p.id,
                track_number=track_number,
                track_title=track_title,
                duration=duration,
                file_url=uploaded_url,
            )
        )
        session.commit()

    return RedirectResponse(url=f"/manage-tracks/{product_id}", status_code=303)


@router.get("/read/{purchase_id}", response_class=HTMLResponse)
def read_book(request: Request, purchase_id: int):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login?next=/my-library", status_code=303)

    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        p = session.get(Purchase, purchase_id)
        if not p or not c or p.customer_id != c.id or p.status != "paid":
            return HTMLResponse(
                content="<h1 style='text-align:center; padding:50px;'>Unauthorized or unpaid document access.</h1>",
                status_code=403,
            )

        return (
            f"<html><body style='margin:0; height:100vh; display:flex; flex-direction:column;'>"
            f"<div style='background:#2c3e50; color:white; padding:12px 20px; display:flex; justify-content:space-between; align-items:center;'>"
            f"<h3 style='margin:0; font-size:16px;'>Gophigo Reader — {p.book_title}</h3>"
            f"<a href='/my-library' style='color:#f1c40f; text-decoration:none; font-weight:bold;'>← My Library</a></div>"
            f"<iframe src='https://docs.google.com/viewer?url={p.pdf_file}&embedded=true' style='flex:1; border:none; width:100%; height:100vh;'></iframe>"
            f"</body></html>"
        )


@router.get("/play-media/{purchase_id}", response_class=HTMLResponse)
def play_media(request: Request, purchase_id: int):
    get_navbar, FOOTER, _ = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login?next=/my-library", status_code=303)

    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        p = session.get(Purchase, purchase_id)
        if not p or not c or p.customer_id != c.id or p.status != "paid":
            return HTMLResponse(
                content="<h1 style='text-align:center; padding:50px;'>Unauthorized or unpaid media access.</h1>",
                status_code=403,
            )

        product = session.exec(
            select(Product).where(Product.title == p.book_title, Product.author_id == p.author_id)
        ).first()
        cover = product.cover_image if (product and product.cover_image) else ""
        artist_info = product.cast_or_artist if (product and product.cast_or_artist) else "Gophigo Exclusive"

        media_url = p.pdf_file or ""
        if "res.cloudinary.com" in media_url and "/upload/" in media_url:
            media_url = media_url.replace("/upload/", "/upload/f_auto,q_auto/", 1)

        is_audio = any(ext in media_url.lower() for ext in [".mp3", ".wav", ".m4a", ".ogg"])
        watermark_text = f"{c.email} • ID:{(p.reference or '')[:8].upper()}"
        vip_badge = (
            f"<span style='background:#f1c40f; color:#1a252f; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;'>🏆 {p.supporter_tier}</span>"
            if p.supporter_tier and p.supporter_tier != "Standard"
            else ""
        )

        if is_audio:
            player_html = f"""
            <div style="max-width:420px; margin:20px auto; background:#111827; padding:25px; border-radius:14px; border:1px solid #374151;">
                <img src="{cover}" style="width:220px; height:220px; object-fit:contain; background:#1f2937; border-radius:10px; box-shadow:0 8px 25px rgba(0,0,0,0.6); margin-bottom:15px;">
                <h3 style="margin:5px 0; color:white;">{p.book_title}</h3>
                <p style="color:#9ca3af; font-size:13px; margin:0 0 15px;">{artist_info}</p>
                {vip_badge}
                <audio id="mediaPlayer" controls autoplay controlsList="nodownload" oncontextmenu="return false;" style="width:100%; margin-top:15px;">
                    <source src="{media_url}">
                </audio>
                <p style="font-size:11px; color:#6b7280; margin-top:12px;">Licensed stream: {watermark_text}</p>
            </div>
            """
        else:
            player_html = f"""
            <div id="cinemaStage" oncontextmenu="return false;" style="position:relative; max-width:900px; margin:20px auto; background:black; border-radius:12px; overflow:hidden; box-shadow:0 10px 30px rgba(0,0,0,0.7);">
                <video id="mediaPlayer" controls autoplay playsinline controlsList="nodownload noplaybackrate" disablePictureInPicture oncontextmenu="return false;" style="width:100%; max-height:75vh; display:block;">
                    <source src="{media_url}">
                </video>
                <div id="piracyWatermark" style="position:absolute; top:12%; left:8%; color:rgba(255,255,255,0.28); font-size:13px; font-weight:bold; pointer-events:none; user-select:none; text-shadow:1px 1px 2px black; transition:all 1.5s ease;">
                    {watermark_text}
                </div>
            </div>
            <div style="margin-top:10px;">
                {vip_badge}
                <button onclick="setSpeed(1)" style="background:#374151; color:white; border:none; padding:6px 12px; border-radius:5px; cursor:pointer; margin:0 3px;">1x</button>
                <button onclick="setSpeed(1.25)" style="background:#374151; color:white; border:none; padding:6px 12px; border-radius:5px; cursor:pointer; margin:0 3px;">1.25x</button>
                <button onclick="setSpeed(1.5)" style="background:#374151; color:white; border:none; padding:6px 12px; border-radius:5px; cursor:pointer; margin:0 3px;">1.5x</button>
            </div>
            <script>
                function setSpeed(rate) {{
                    document.getElementById('mediaPlayer').playbackRate = rate;
                }}
                setInterval(function() {{
                    var wm = document.getElementById('piracyWatermark');
                    if (wm) {{
                        wm.style.top = (10 + Math.floor(Math.random() * 70)) + '%';
                        wm.style.left = (5 + Math.floor(Math.random() * 65)) + '%';
                    }}
                }}, 6000);
            </script>
            """

        extra_tracks = []
        if product:
            extra_tracks = session.exec(
                select(ProductTrack).where(ProductTrack.product_id == product.id).order_by(ProductTrack.track_number)
            ).all()

        playlist_html = ""
        if extra_tracks:
            safe_main = p.book_title.replace("'", "\\'")
            items = f"<button onclick=\"switchMedia('{media_url}', '{safe_main}')\" style='display:block; width:100%; text-align:left; padding:10px; margin-bottom:6px; background:#1f2937; color:#f1c40f; border:1px solid #374151; border-radius:6px; cursor:pointer; font-weight:bold;'>1. {p.book_title} (Main)</button>"
            for idx, tr in enumerate(extra_tracks, start=2):
                tr_url = (
                    tr.file_url.replace("/upload/", "/upload/f_auto,q_auto/", 1)
                    if "res.cloudinary.com" in tr.file_url
                    else tr.file_url
                )
                safe_tr = tr.track_title.replace("'", "\\'")
                dur_tag = f" ({tr.duration})" if tr.duration else ""
                items += f"<button onclick=\"switchMedia('{tr_url}', '{safe_tr}')\" style='display:block; width:100%; text-align:left; padding:10px; margin-bottom:6px; background:#111827; color:white; border:1px solid #374151; border-radius:6px; cursor:pointer;'>{idx}. {tr.track_title}{dur_tag}</button>"
            playlist_html = f"""
            <div style="max-width:600px; margin:20px auto; text-align:left; background:#0f172a; padding:15px; border-radius:10px; border:1px solid #1e293b;">
                <h4 style="margin:0 0 10px 0; color:#f1c40f;">💿 Full Tracklist / Episodes</h4>
                {items}
            </div>
            <script>
                function switchMedia(newUrl, title) {{
                    var player = document.getElementById('mediaPlayer');
                    if (player) {{
                        player.src = newUrl;
                        player.play();
                    }}
                }}
            </script>
            """

        return f"""
        <html><body style="font-family:Poppins, Arial, sans-serif; background:#0b0f19; color:white; margin:0;" oncontextmenu="return false;">
            {get_navbar(request)}
            <div style="padding:30px 15px; text-align:center;">
                <h2 style="color:#f1c40f; margin-bottom:5px;">🎬 Gophigo Premiere Vault</h2>
                <p style="color:#9ca3af; margin-top:0; font-size:14px;">{p.book_title} • {artist_info}</p>
                {player_html}
                {playlist_html}
                <div style="margin-top:25px;">
                    <a href="/my-library" style="background:#3498db; color:white; padding:12px 25px; text-decoration:none; border-radius:6px; font-weight:bold;">← Back to My Library</a>
                </div>
            </div>
            {FOOTER}
        </body></html>
        """


@router.get("/logout")
def logout():
    res = RedirectResponse(url="/", status_code=303)
    res.delete_cookie("author_email")
    return res


@router.get("/author/publish-digital", response_class=HTMLResponse)
def publish_digital_page(request: Request):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/publish-digital", status_code=303)

    return HTMLResponse(
        content=f"""
        <!DOCTYPE html>
        <html>
        <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Publish Digital Work — Gophigo</title></head>
        <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
            {get_navbar(request)}
            <div style="max-width:560px; margin:30px auto; padding:0 15px;">
                <div style="background:white; padding:26px; border-radius:14px; box-shadow:0 3px 12px rgba(0,0,0,0.07);">
                    <h2 style="margin-top:0;">📚 Publish Book, Media, Manual or Newspaper</h2>
                    <form action="/author/publish-digital" method="POST" enctype="multipart/form-data" style="display:grid; gap:12px;">
                        <select name="category" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                            <option value="Book">Book (eBook / Paperback)</option>
                            <option value="Media">Media (Music / Movie / Series)</option>
                            <option value="Manual">Academic Manual / Notes</option>
                            <option value="Newspaper">Newspaper / Magazine</option>
                            <option value="Law">Law &amp; Policy Document</option>
                            <option value="Ticket">Event Ticket</option>
                        </select>
                        <input type="text" name="title" placeholder="Title of Work" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                        <input type="number" name="price" placeholder="Price in TZS (e.g. 10000)" min="500" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                        <input type="text" name="cast_or_artist" placeholder="Author / Artist / Publisher Name (Optional)" style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                        <div><label style="font-size:12px; font-weight:bold;">Cover Image *</label><input type="file" name="cover" accept="image/*" required style="width:100%; margin-top:4px;"></div>
                        <div><label style="font-size:12px; font-weight:bold;">Content File (PDF / MP3 / MP4) *</label><input type="file" name="content_file" required style="width:100%; margin-top:4px;"></div>
                        <button type="submit" style="background:#27ae60; color:white; border:none; padding:12px; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer;">🚀 Publish Now</button>
                    </form>
                </div>
            </div>
            {FOOTER}
        </body>
        </html>
        """
    )


@router.post("/author/publish-digital")
def submit_digital_work(
    request: Request,
    category: str = Form(...),
    title: str = Form(...),
    price: float = Form(...),
    cast_or_artist: str = Form(None),
    cover: UploadFile = File(...),
    content_file: UploadFile = File(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    cover_url = cloudinary.uploader.upload(cover.file, folder="gophigo_covers", resource_type="auto").get("secure_url")
    res_type = "video" if category == "Media" else "raw"
    file_url = cloudinary.uploader.upload(content_file.file, folder="gophigo_files", resource_type=res_type).get("secure_url")

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        total_products = len(session.exec(select(Product)).all())
        code = f"GOP-{datetime.now().year}-{total_products + 1:04d}"
        status = "Approved" if author.kyc_status == "Verified" else "Pending KYC"

        session.add(
            Product(
                author_id=author.id,
                title=title.strip(),
                category=category,
                cast_or_artist=cast_or_artist.strip() if cast_or_artist else author.fullname,
                price=float(price),
                cover_image=cover_url,
                file_url=file_url,
                product_code=code,
                status=status,
            )
        )
        session.commit()

    return RedirectResponse(url="/author-dashboard", status_code=303)

@router.post("/author-dashboard/payout")
def update_author_payout(
    request: Request,
    payout_method: str = Form("Mobile Money"),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        author.payout_method = (payout_method or "Mobile Money").strip()
        author.payout_account = (payout_account or "").strip()
        author.payout_account_name = (payout_account_name or "").strip()
        session.add(author)
        session.commit()

    return RedirectResponse(url="/author-dashboard?msg=Taarifa+za+malipo+zimehifadhiwa!", status_code=303)
