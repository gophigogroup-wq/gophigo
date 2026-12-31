import os
import cloudinary.uploader
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select 

from database import engine
from models import Author, Customer
from security import hash_password, set_signed_cookie, verify_and_upgrade_password

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER 


def _check_password(session: Session, user, plain_password: str) -> bool:
    if not user or not getattr(user, "password", None):
        return False
    result = verify_and_upgrade_password(plain_password, user.password)
    if isinstance(result, tuple):
        is_valid, upgraded_hash = result
        if is_valid and upgraded_hash:
            user.password = upgraded_hash
            session.add(user)
            session.commit()
        return bool(is_valid)
    return bool(result)


def _render_customer_login(request: Request, next_url: str = "/", error_message: str = None, prefill_email: str = ""):
    get_navbar, FOOTER = _shared_ui()
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "page_title": "Customer Login — Gophigo",
            "heading": "Customer Sign In",
            "subtitle": "Log in to buy books, media, event tickets, or book hotels.",
            "form_action": "/customer-login",
            "username_field": False,
            "next_url": next_url,
            "submit_label": "Sign In",
            "footer_prompt": "New to Gophigo?",
            "register_url": f"/customer-register?next={next_url}",
            "register_label": "Create Account",
            "error_message": error_message,
            "prefill_email": prefill_email,
        },
        status_code=401 if error_message else 200,
    )


def _render_author_login(request: Request, error_message: str = None, prefill_email: str = ""):
    get_navbar, FOOTER = _shared_ui()
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "page_title": "Creator & Partner Login — Gophigo",
            "heading": "Creator / Partner Sign In",
            "subtitle": "Manage your books, media, tickets, or hospitality listings.",
            "form_action": "/login",
            "username_field": False,
            "next_url": "/author-dashboard",
            "submit_label": "Open Dashboard",
            "footer_prompt": "Not registered yet?",
            "register_url": "/register",
            "register_label": "Register Now",
            "error_message": error_message,
            "prefill_email": prefill_email,
        },
        status_code=401 if error_message else 200,
    )


@router.get("/customer-login", response_class=HTMLResponse)
def customer_login_page(request: Request, next: str = "/"):
    return _render_customer_login(request, next_url=next)


@router.post("/customer-login")
def process_customer_login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    clean_email = email.strip()
    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == clean_email)).first()
        if _check_password(session, c, password):
            res = RedirectResponse(url=next or "/", status_code=303)
            set_signed_cookie(res, "customer_email", c.email)
            return res

    return _render_customer_login(
        request,
        next_url=next or "/",
        error_message="Wrong password",
        prefill_email=clean_email,
    )

@router.get("/customer-register", response_class=HTMLResponse)
def customer_register_page(request: Request, next: str = "/"):
    get_navbar, FOOTER = _shared_ui()
    return (
        f'<html><head><meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f'<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet"></head>'
        f'<body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:45px 15px;"><div style="background:white; padding:30px; border-radius:12px; max-width:420px; margin:auto; box-shadow:0 4px 16px rgba(0,0,0,0.08);">'
        f'<h2 style="margin-top:0; color:#2c3e50; text-align:center;">Create Customer Account</h2>'
        f'<form action="/customer-register" method="POST">'
        f'<input type="hidden" name="next" value="{next}">'
        f'<input type="text" name="fullname" required placeholder="Full Name" style="width:100%; padding:11px; margin:8px 0; box-sizing:border-box;">'
        f'<input type="email" name="email" required placeholder="Email Address" style="width:100%; padding:11px; margin:8px 0; box-sizing:border-box;">'
        f'<input type="password" name="password" required minlength="6" placeholder="Password (min 6 chars)" style="width:100%; padding:11px; margin:8px 0 14px; box-sizing:border-box;">'
        f'<button type="submit" style="background:#2ecc71; color:white; padding:13px; border:none; width:100%; border-radius:7px; font-weight:bold; font-size:15px; cursor:pointer;">Create Account</button>'
        f'</form>'
        f'<p style="text-align:center; margin-top:15px; font-size:13.5px;">Already have an account? <a href="/customer-login?next={next}" style="color:#3498db; font-weight:bold;">Sign In</a></p>'
        f"</div></div>{FOOTER}</body></html>"
    )


@router.post("/customer-register")
def process_customer_register(
    request: Request,
    fullname: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    clean_email = email.strip()
    with Session(engine) as session:
        existing = session.exec(select(Customer).where(Customer.email == clean_email)).first()
        if existing:
            return _render_customer_login(
                request,
                next_url=next or "/",
                error_message="Email already registered. Please sign in.",
                prefill_email=clean_email,
            )

        c = Customer(fullname=fullname.strip(), email=clean_email, password=hash_password(password))
        session.add(c)
        session.commit()

    res = RedirectResponse(url=next or "/", status_code=303)
    set_signed_cookie(res, "customer_email", clean_email)
    return res
@router.get("/register", response_class=HTMLResponse)
def author_register_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Partner Registration — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f4f4; margin:0; color:#1e293b;">
    {get_navbar(request)}
    <div style="padding:36px 15px;">
        <div style="background:white; padding:28px; border-radius:12px; max-width:520px; margin:auto; box-shadow:0 4px 16px rgba(0,0,0,0.08);">
            <h2 style="margin-top:0; color:#2c3e50; text-align:center;">Creator &amp; Partner Registration</h2>
            <form action="/register" method="POST" enctype="multipart/form-data">
                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Full Name / Company Name *</label>
                <input type="text" name="fullname" required placeholder="Jina kamili au jina la kampuni" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; box-sizing:border-box;">

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Email Address *</label>
                <input type="email" name="email" required placeholder="mfano@email.com" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; box-sizing:border-box;">

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Mobile Money / Phone Number (e.g. 0712...) *</label>
                <input type="tel" name="phone_number" required placeholder="07..." style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; box-sizing:border-box;">

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Account Type (Aina ya Akaunti) *</label>
                <select name="account_type" id="accountTypeSelect" required onchange="toggleKycFields()" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; background:white;">
                    <option value="individual">Individual (Mtu Binafsi)</option>
                    <option value="company">Company / Business (Kampuni / Taasisi)</option>
                </select>

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Payout Destination Type (Njia ya Mgao) *</label>
                <select name="payout_method" id="payoutMethodSelect" required onchange="toggleBankField()" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; background:white;">
                    <option value="Mobile Money">Mobile Money (Simu - M-Pesa / Mixx / Airtel / Halopesa)</option>
                    <option value="Lipa Namba">Lipa Namba (Merchant Till)</option>
                    <option value="Bank">Bank Account (Benki)</option>
                </select>

                <div id="bankNameWrapper" style="display:none; margin-bottom:12px;">
                    <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Select Bank Name (Chagua Benki) *</label>
                    <select name="payout_bank_name" id="bankNameSelect" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; background:white;">
                        <option value="">-- Chagua Benki --</option>
                        <option value="NMB">NMB Bank</option>
                        <option value="CRDB">CRDB Bank</option>
                        <option value="NBC">NBC Bank</option>
                        <option value="KCB">KCB Bank Tanzania</option>
                        <option value="Stanbic">Stanbic Bank Tanzania</option>
                        <option value="Absa">Absa Bank Tanzania</option>
                        <option value="Exim">Exim Bank Tanzania</option>
                        <option value="Equity">Equity Bank Tanzania</option>
                        <option value="DTB">Diamond Trust Bank (DTB)</option>
                        <option value="Azania">Azania Bank</option>
                        <option value="TCB">Tanzania Commercial Bank (TCB)</option>
                        <option value="OTHER">Benki Nyingine</option>
                    </select>
                </div>

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Payout Number / Lipa Namba / Account Number *</label>
                <input type="text" name="payout_account" required placeholder="Mfano: 0712345678, Lipa Namba, au Namba ya Akaunti" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; box-sizing:border-box;">

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Account / Lipa Namba Holder Name *</label>
                <input type="text" name="payout_account_name" required placeholder="Jina la mwenye akaunti / kampuni" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:12px; box-sizing:border-box;">

                <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Create Password *</label>
                <input type="password" name="password" required minlength="6" placeholder="Minimum 6 characters" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; margin-bottom:14px; box-sizing:border-box;">

                <div id="kycIndividualBox" style="background:#f8fafc; border:1px solid #e2e8f0; padding:12px; border-radius:8px; margin-bottom:14px;">
                    <strong style="display:block; font-size:13px; margin-bottom:8px;">Partner Verification (KYC — Mtu Binafsi)</strong>
                    <label style="display:block; font-weight:600; font-size:12px; margin-bottom:4px;">NIDA National ID Number (20 digits) *</label>
                    <input type="text" name="nida_number" id="nidaNumberInput" placeholder="19900101..." style="width:100%; padding:9px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:10px; box-sizing:border-box;">
                    <label style="display:block; font-weight:600; font-size:12px; margin-bottom:4px;">Upload NIDA ID / Passport *</label>
                    <input type="file" name="nida_document" id="nidaFileInput" accept=".jpg,.jpeg,.png,.pdf" style="width:100%; font-size:12.5px;">
                </div>

                <div id="kycCompanyBox" style="display:none; background:#f0f9ff; border:1px solid #bae6fd; padding:12px; border-radius:8px; margin-bottom:14px;">
                    <strong style="display:block; font-size:13px; margin-bottom:8px; color:#0c4a6e;">Company Verification (KYC — Kampuni / Biashara)</strong>
                    <label style="display:block; font-weight:600; font-size:12px; margin-bottom:4px;">BRELLA Registration / Incorporation Number *</label>
                    <input type="text" name="brella_number" id="brellaNumberInput" placeholder="Mfano: 123456 / BN-..." style="width:100%; padding:9px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:10px; box-sizing:border-box;">
                    <label style="display:block; font-weight:600; font-size:12px; margin-bottom:4px;">Upload BRELLA Certificate of Registration / Incorporation *</label>
                    <input type="file" name="brella_document" id="brellaFileInput" accept=".jpg,.jpeg,.png,.pdf" style="width:100%; font-size:12.5px;">
                </div>

                <button type="submit" style="background:#2ecc71; color:white; padding:13px; border:none; width:100%; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer;">Register Now</button>
            </form>
            <p style="text-align:center; margin-top:14px; font-size:13px;">Already registered? <a href="/login" style="color:#3498db; font-weight:bold;">Sign In</a></p>
        </div>
    </div>
    <script>
    function toggleBankField() {{
        const method = document.getElementById('payoutMethodSelect').value;
        const isBank = method.toLowerCase().includes('bank');
        document.getElementById('bankNameWrapper').style.display = isBank ? 'block' : 'none';
        document.getElementById('bankNameSelect').required = isBank;
        if (!isBank) document.getElementById('bankNameSelect').value = '';
    }}
    function toggleKycFields() {{
        const isCompany = document.getElementById('accountTypeSelect').value === 'company';
        document.getElementById('kycIndividualBox').style.display = isCompany ? 'none' : 'block';
        document.getElementById('kycCompanyBox').style.display = isCompany ? 'block' : 'none';
        document.getElementById('nidaNumberInput').required = !isCompany;
        document.getElementById('nidaFileInput').required = !isCompany;
        document.getElementById('brellaNumberInput').required = isCompany;
        document.getElementById('brellaFileInput').required = isCompany;
    }}
    toggleBankField();
    toggleKycFields();
    </script>
    {FOOTER}
</body>
</html>"""


@router.post("/register")
def process_author_register(
    request: Request,
    fullname: str = Form(...),
    email: str = Form(...),
    phone_number: str = Form(...),
    password: str = Form(...),
    account_type: str = Form("individual"),
    payout_method: str = Form("Mobile Money"),
    payout_bank_name: str = Form(""),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    nida_number: str = Form(""),
    nida_document: UploadFile = File(None),
    brella_number: str = Form(""),
    brella_document: UploadFile = File(None),
):
    clean_email = email.strip()
    acct_type_clean = (account_type or "individual").strip().lower()
    method_clean = (payout_method or "Mobile Money").strip()
    bank_name_clean = (payout_bank_name or "").strip()

    if "bank" in method_clean.lower() and not bank_name_clean:
        return HTMLResponse("<script>alert('❌ Tafadhali chagua jina la benki yako.'); window.history.back();</script>", status_code=400)

    final_payout_method = f"Bank - {bank_name_clean}" if ("bank" in method_clean.lower() and bank_name_clean) else method_clean

    nida_url = None
    brella_url = None
    if acct_type_clean == "company":
        if not brella_number.strip() or not brella_document or not brella_document.filename:
            return HTMLResponse("<script>alert('❌ Kwa kampuni, tafadhali weka namba na pakia BRELLA Certificate of Registration.'); window.history.back();</script>", status_code=400)
        up = cloudinary.uploader.upload(brella_document.file, folder="gophigo_kyc_brella", resource_type="auto")
        brella_url = up.get("secure_url")
    else:
        if not nida_number.strip() or not nida_document or not nida_document.filename:
            return HTMLResponse("<script>alert('❌ Tafadhali weka namba yako ya NIDA na pakia kitambulisho.'); window.history.back();</script>", status_code=400)
        up = cloudinary.uploader.upload(nida_document.file, folder="gophigo_kyc_nida", resource_type="auto")
        nida_url = up.get("secure_url")

    with Session(engine) as session:
        existing = session.exec(select(Author).where(Author.email == clean_email)).first()
        if existing:
            return _render_author_login(request, error_message="Email already registered. Please sign in.", prefill_email=clean_email)

        author = Author(
            fullname=fullname.strip(),
            email=clean_email,
            phone_number=phone_number.strip(),
            password=hash_password(password),
            book_title="General Partner",
            account_type=acct_type_clean,
            payout_method=final_payout_method,
            payout_bank_name=bank_name_clean or None,
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip(),
            nida_number=nida_number.strip() or None,
            nida_doc_url=nida_url,
            brella_number=brella_number.strip() or None,
            brella_document_url=brella_url,
        )
        session.add(author)
        session.commit()

    res = RedirectResponse(url="/author-dashboard", status_code=303)
    set_signed_cookie(res, "author_email", clean_email)
    return res

@router.get("/login", response_class=HTMLResponse)
def author_login_page(request: Request):
    return _render_author_login(request)


@router.post("/login")
def process_author_login(request: Request, email: str = Form(...), password: str = Form(...)):
    clean_email = email.strip()
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == clean_email)).first()
        if _check_password(session, author, password):
            res = RedirectResponse(url="/author-dashboard", status_code=303)
            set_signed_cookie(res, "author_email", author.email)
            return res

    return _render_author_login(request, error_message="Wrong password", prefill_email=clean_email)


@router.post("/admin-login")
def process_admin_login(request: Request, username: str = Form(...), password: str = Form(...)):
    get_navbar, FOOTER = _shared_ui()
    admin_user = os.environ.get("ADMIN_USERNAME", "admin")
    admin_pass = os.environ.get("ADMIN_PASSWORD", "")

    if username.strip() == admin_user and admin_pass and password == admin_pass:
        res = RedirectResponse(url="/admin", status_code=303)
        set_signed_cookie(res, "admin_session", "true")
        return res

    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "page_title": "Admin Login — Gophigo",
            "heading": "Executive Admin Sign In",
            "subtitle": "Restricted access for Gophigo governance and operations.",
            "form_action": "/admin-login",
            "username_field": True,
            "next_url": "/admin",
            "submit_label": "Enter Control Center",
            "footer_prompt": "Storefront operator?",
            "register_url": "/",
            "register_label": "Back to Store",
            "error_message": "Wrong password",
            "prefill_email": username.strip(),
        },
        status_code=401,
    )
@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request, role: str = "customer", msg: str = "", err: str = ""):
    get_navbar, FOOTER = _shared_ui()
    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:bold;">✅ {msg}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:bold;">⚠️ {err}</div>'

    return (
        f'<html><head><meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f'<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet"></head>'
        f'<body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:45px 15px;"><div style="background:white; padding:30px; border-radius:12px; max-width:420px; margin:auto; box-shadow:0 4px 16px rgba(0,0,0,0.08);">'
        f'<h2 style="margin-top:0; color:#2c3e50; text-align:center;">Reset Password</h2>'
        f'{banner}'
        f'<form action="/forgot-password" method="POST">'
        f'<label style="font-size:12.5px; font-weight:bold;">Akaunti ya:</label>'
        f'<select name="role" style="width:100%; padding:10px; margin:6px 0 12px; border:1px solid #ccc; border-radius:6px; background:white;">'
        f'<option value="customer" {"selected" if role == "customer" else ""}>Customer</option>'
        f'<option value="author" {"selected" if role == "author" else ""}>Creator / Partner</option>'
        f'</select>'
        f'<input type="email" name="email" required placeholder="Email Address" style="width:100%; padding:11px; margin:6px 0 12px; box-sizing:border-box;">'
        f'<input type="password" name="new_password" required minlength="6" placeholder="New Password (min 6 chars)" style="width:100%; padding:11px; margin:6px 0 14px; box-sizing:border-box;">'
        f'<button type="submit" style="background:#3498db; color:white; padding:13px; border:none; width:100%; border-radius:7px; font-weight:bold; font-size:15px; cursor:pointer;">Update Password</button>'
        f'</form>'
        f'<p style="text-align:center; margin-top:15px; font-size:13.5px;"><a href="/customer-login" style="color:#2c3e50; font-weight:bold;">Back to Login</a></p>'
        f'</div></div>{FOOTER}</body></html>'
    )


@router.post("/forgot-password", response_class=HTMLResponse)
def process_forgot_password(
    request: Request,
    role: str = Form("customer"),
    email: str = Form(...),
    new_password: str = Form(...),
):
    from urllib.parse import quote

    clean_email = email.strip()
    if len((new_password or "").strip()) < 6:
        return RedirectResponse(
            url=f"/forgot-password?role={role}&err={quote('Password lazima iwe na angalau herufi 6.')}",
            status_code=303,
        )

    with Session(engine) as session:
        if role == "author":
            user = session.exec(select(Author).where(Author.email == clean_email)).first()
            login_url = "/login"
        else:
            user = session.exec(select(Customer).where(Customer.email == clean_email)).first()
            login_url = "/customer-login"

        if not user:
            return RedirectResponse(
                url=f"/forgot-password?role={role}&err={quote('Email hiyo haijasajiliwa kwenye mfumo.')}",
                status_code=303,
            )

        user.password = hash_password(new_password.strip())
        session.add(user)
        session.commit()

    return RedirectResponse(url=login_url, status_code=303)
    
