from datetime import datetime
import secrets
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, Employee, Product, Purchase
from security import get_signed_cookie, hash_password, set_signed_cookie, verify_and_upgrade_password

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _format_dt(val, fallback: str = "—") -> str:
    if not val:
        return fallback
    if isinstance(val, datetime):
        return val.strftime("%d %b %Y, %H:%M")
    return str(val)


def _stage_badge(status: str) -> tuple[str, str]:
    st = (status or "").strip()
    if st == "Under Supervisor Review":
        return "⏳ With Supervisor", "background: #e8f4fd; color: #1b6ca8;"
    if st == "Pending Final Approval":
        return "🔍 With Final Approver", "background: #f3e8fd; color: #6c3483;"
    if st == "Pending Deletion":
        return "🚩 Flagged for Deletion", "background: #fdecea; color: #c0392b;"
    return st or "In Progress", "background: #eef2f7; color: #2c3e50;"


def _serialize_submission(session: Session, a: Author) -> dict:
    product = session.exec(
        select(Product).where(Product.author_id == a.id).order_by(Product.id.desc())
    ).first()

    title = product.title if product else (a.book_title or "Untitled Submission")
    category = product.category if product else (a.book_format or "Book")
    cover = (
        (product.cover_image if product and product.cover_image else a.cover_image)
        or "https://via.placeholder.com/100x140?text=Gophigo"
    )
    price = float(product.price if product else (a.ebook_price or 0))
    uploaded_raw = getattr(product, "created_at", None) or getattr(a, "created_at", None)
    approved_raw = getattr(product, "approved_at", None) or getattr(a, "approved_at", None)

    raw_status = a.book_status or "Pending Review"
    is_approved = raw_status.lower() == "approved"
    stage_label, stage_style = _stage_badge(raw_status)

    return {
        "id": a.id,
        "title": title,
        "category": category,
        "cover": cover,
        "creator_name": a.fullname or "Creator",
        "reg_no": a.author_reg_no or f"GOP-AUTH-2026-{a.id:04d}",
        "price_display": f"{price:,.0f}",
        "date_uploaded": _format_dt(uploaded_raw, fallback="Submitted"),
        "date_approved": _format_dt(approved_raw, fallback="Approved") if is_approved else "Pending Approval",
        "status": raw_status,
        "stage_label": stage_label,
        "stage_style": stage_style,
        "is_read": bool(getattr(a, "is_read", False)),
    }


def _render_employee_login(request: Request, error_message: str = None, prefill_email: str = ""):
    get_navbar, FOOTER = _shared_ui()
    err_html = (
        f'<div style="background:#fdecea; border:1px solid #e74c3c; color:#c0392b; padding:10px; border-radius:6px; font-size:13.5px; font-weight:bold; text-align:center; margin-bottom:12px;">⚠️ {error_message}</div>'
        if error_message
        else ""
    )
    return HTMLResponse(
        content=(
            f'<html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>'
            f'<body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
            f'<div style="padding:50px 15px;"><div style="background:white; padding:30px; border-radius:10px; max-width:400px; margin:auto; box-shadow:0 4px 12px rgba(0,0,0,0.08);">'
            f'<h2 style="color:#f39c12; text-align:center; margin-top:0;">Staff Login</h2>'
            f'{err_html}'
            f'<form action="/employee-login" method="POST">'
            f'<input type="email" name="email" value="{prefill_email}" required style="width:100%; padding:10px; margin:8px 0; box-sizing:border-box;" placeholder="Staff Email">'
            f'<input type="password" name="password" required style="width:100%; padding:10px; margin:8px 0 14px; box-sizing:border-box;" placeholder="Password">'
            f'<button type="submit" style="background:#f39c12; color:white; padding:12px; border:none; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">Sign In</button>'
            f'</form>'
            f'<p style="text-align:center; margin-top:15px;"><a href="/forgot-password" style="color:#e74c3c; text-decoration:none;">Forgot Password?</a></p>'
            f'<p style="text-align:center;"><a href="/admin-login" style="color:#2c3e50; text-decoration:none;">Admin Login</a></p>'
            f"</div></div>{FOOTER}</body></html>"
        ),
        status_code=401 if error_message else 200,
    )


@router.get("/customer-gateway", response_class=HTMLResponse)
def customer_gateway(request: Request, next: str = "/"):
    get_navbar, FOOTER = _shared_ui()
    return (
        f'<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:50px 15px;"><div style="background:white; padding:35px; border-radius:10px; max-width:400px; margin:auto; text-align:center; box-shadow:0 4px 12px rgba(0,0,0,0.08);">'
        f'<h2 style="margin-top:0; color:#2c3e50;">Before you continue...</h2>'
        f'<a href="/customer-login?next={next}" style="background:#3498db; color:white; padding:12px; text-decoration:none; border-radius:6px; display:block; margin-bottom:12px; font-weight:bold;">Customer Login</a>'
        f'<a href="/customer-register?next={next}" style="background:#2ecc71; color:white; padding:12px; text-decoration:none; border-radius:6px; display:block; font-weight:bold;">Create Customer Account</a>'
        f"</div></div>{FOOTER}</body></html>"
    )


@router.get("/customer-logout")
def customer_logout():
    res = RedirectResponse(url="/", status_code=303)
    res.delete_cookie("customer_email")
    return res


@router.get("/employee-login", response_class=HTMLResponse)
def employee_login_page(request: Request):
    return _render_employee_login(request)


@router.post("/employee-login")
def process_employee_login(request: Request, email: str = Form(...), password: str = Form(...)):
    clean_email = email.strip()
    with Session(engine) as session:
        e = session.exec(select(Employee).where(Employee.email == clean_email)).first()
        if e and getattr(e, "password", None):
            result = verify_and_upgrade_password(password, e.password)
            is_valid, upgraded = result if isinstance(result, tuple) else (bool(result), None)
            if is_valid:
                if upgraded:
                    e.password = upgraded
                    session.add(e)
                    session.commit()
                url = "/employee-change-password" if e.must_change_password else "/employee-dashboard"
                res = RedirectResponse(url=url, status_code=303)
                set_signed_cookie(res, "employee_email", e.email)
                return res
    return _render_employee_login(request, error_message="Wrong password", prefill_email=clean_email)


@router.get("/employee-change-password", response_class=HTMLResponse)
def employee_change_password_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    if not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)
    return (
        f'<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:50px 15px;"><div style="background:white; padding:30px; border-radius:10px; max-width:400px; margin:auto;">'
        f'<h2 style="text-align:center; color:#e74c3c; margin-top:0;">Set New Staff Password</h2>'
        f'<form action="/employee-change-password" method="POST">'
        f'<input type="password" name="new_password" required minlength="6" style="width:100%; padding:10px; margin:10px 0; box-sizing:border-box;" placeholder="New Password">'
        f'<button type="submit" style="background:#e74c3c; color:white; padding:12px; border:none; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">Update Password</button>'
        f"</form></div></div>{FOOTER}</body></html>"
    )


@router.post("/employee-change-password")
def process_employee_change_password(request: Request, new_password: str = Form(...)):
    emp_email = get_signed_cookie(request, "employee_email")
    if not emp_email:
        return RedirectResponse(url="/employee-login", status_code=303)
    with Session(engine) as session:
        e = session.exec(select(Employee).where(Employee.email == emp_email)).first()
        if e:
            e.password = hash_password(new_password)
            e.must_change_password = False
            session.add(e)
            session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)


@router.get("/employee-dashboard", response_class=HTMLResponse)
def employee_dashboard(request: Request):
    get_navbar, FOOTER = _shared_ui()
    employee_email = get_signed_cookie(request, "employee_email")
    if not employee_email:
        return RedirectResponse(url="/employee-login", status_code=303)

    with Session(engine) as session:
        e = session.exec(select(Employee).where(Employee.email == employee_email)).first()
        if not e:
            return RedirectResponse(url="/employee-login", status_code=303)
        if e.must_change_password:
            return RedirectResponse(url="/employee-change-password", status_code=303)

        if e.role == "Reviewer":
            target_status = "Pending Review"
            forwarded_statuses = ["Under Supervisor Review", "Pending Final Approval", "Pending Deletion"]
        elif e.role == "Supervisor":
            target_status = "Under Supervisor Review"
            forwarded_statuses = ["Pending Final Approval", "Pending Deletion"]
        else:
            target_status = "Pending Final Approval"
            forwarded_statuses = ["Pending Deletion"]

        pending_authors = session.exec(
            select(Author).where(Author.book_status == target_status).order_by(Author.id.asc())
        ).all()
        forwarded_authors = session.exec(
            select(Author).where(Author.book_status.in_(forwarded_statuses)).order_by(Author.id.desc())
        ).all()
        approved_authors = session.exec(
            select(Author).where(Author.book_status == "Approved").order_by(Author.id.desc())
        ).all()

        queue_items = [_serialize_submission(session, a) for a in pending_authors]
        forwarded_items = [_serialize_submission(session, a) for a in forwarded_authors]
        approved_items = [_serialize_submission(session, a) for a in approved_authors[:30]]
        inspected_count = sum(1 for item in queue_items if item["is_read"])

        return templates.TemplateResponse(
            request=request,
            name="dashboards/employee_dashboard.html",
            context={
                "navbar": get_navbar(request),
                "footer": FOOTER,
                "role": e.role,
                "staff_name": e.fullname,
                "staff_email": e.email,
                "queue_items": queue_items,
                "forwarded_items": forwarded_items,
                "approved_items": approved_items,
                "inspected_count": inspected_count,
            },
        )


@router.get("/employee-read/{author_id}", response_class=HTMLResponse)
def employee_read_book(request: Request, author_id: int, readonly: int = 0):
    if not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)

    with Session(engine) as session:
        a = session.get(Author, author_id)
        if not a:
            return HTMLResponse(content="<h1>Item not found.</h1>", status_code=404)

        if not readonly:
            a.is_read = True
            session.add(a)
            session.commit()

        product = session.exec(
            select(Product).where(Product.author_id == a.id).order_by(Product.id.desc())
        ).first()
        title = product.title if product else a.book_title
        category = product.category if product else (a.book_format or "Book")
        file_url = (product.file_url if product and product.file_url else a.pdf_file) or ""
        cover_url = (product.cover_image if product and product.cover_image else a.cover_image) or ""
        price = float(product.price if product else (a.ebook_price or 0))

        back_label = "← Back to Dashboard" if readonly else "✓ Done & Back to Queue"
        header_bar = (
            f"<div style='background:#1a252f; color:white; padding:14px 20px; display:flex; justify-content:space-between; align-items:center; font-family:Poppins, Arial, sans-serif;'>"
            f"<div><strong>Staff Inspection ({category})</strong> — {title}</div>"
            f"<a href='/employee-dashboard' style='background:#2ecc71; color:white; padding:7px 14px; border-radius:5px; text-decoration:none; font-weight:bold;'>{back_label}</a>"
            f"</div>"
        )

        if category == "Media" and file_url:
            is_audio = any(ext in file_url.lower() for ext in [".mp3", ".wav", ".m4a", ".ogg"])
            media_tag = (
                f"<audio controls style='width:100%; max-width:450px; margin-top:20px;'><source src='{file_url}'></audio>"
                if is_audio
                else f"<video controls style='width:100%; max-width:820px; max-height:70vh; margin-top:20px; border-radius:10px; background:black;'><source src='{file_url}'></video>"
            )
            return HTMLResponse(
                content=f"<html><body style='margin:0; background:#0f172a; color:white; font-family:Poppins, Arial, sans-serif; text-align:center;'>{header_bar}<div style='padding:30px 15px;'><h2>{title}</h2><p style='color:#94a3b8;'>Creator: {a.fullname} • Price: {price:,.0f} TZS</p>{media_tag}</div></body></html>"
            )

        if file_url and category not in ["Ticket", "Hotel"]:
            return HTMLResponse(
                content=f"<html><body style='margin:0; height:100vh; display:flex; flex-direction:column;'>{header_bar}<iframe src='https://docs.google.com/viewer?url={file_url}&embedded=true' style='flex:1; border:none; width:100%; height:100vh;'></iframe></body></html>"
            )

        loc_line = (
            f"<p><strong>Location:</strong> {product.district or ''}, {product.region or ''} ({product.address or ''})</p>"
            if (product and category == "Hotel")
            else ""
        )
        return HTMLResponse(
            content=f"""
            <html><body style="margin:0; background:#f4f4f4; font-family:Poppins, Arial, sans-serif;">
                {header_bar}
                <div style="max-width:560px; margin:35px auto; background:white; padding:28px; border-radius:12px; box-shadow:0 4px 15px rgba(0,0,0,0.08); text-align:center;">
                    <img src="{cover_url}" style="max-width:240px; max-height:280px; object-fit:contain; border-radius:8px; margin-bottom:15px;">
                    <h2 style="margin:0 0 8px; color:#2c3e50;">{title}</h2>
                    <p style="margin:4px 0;"><strong>Category:</strong> {category}</p>
                    <p style="margin:4px 0;"><strong>Listed Price:</strong> {price:,.0f} TZS</p>
                    {loc_line}
                    <hr style="border:none; border-top:1px solid #eee; margin:16px 0;">
                    <p style="margin:4px 0;"><strong>Creator / Organizer:</strong> {a.fullname}</p>
                    <p style="margin:4px 0;"><strong>NIDA / KYC Status:</strong> {a.kyc_status}</p>
                </div>
            </body></html>
            """
        )


@router.get("/employee-forward/{author_id}/{new_status}")
def employee_forward(request: Request, author_id: int, new_status: str):
    if not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)
    with Session(engine) as session:
        a = session.get(Author, author_id)
        if a:
            a.book_status = new_status
            a.is_read = False
            session.add(a)
            session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)


@router.get("/employee-approve/{author_id}")
def employee_approve(request: Request, author_id: int):
    if not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)

    with Session(engine) as session:
        a = session.get(Author, author_id)
        if a:
            now_dt = datetime.utcnow()
            a.book_status = "Approved"
            if hasattr(a, "approved_at"):
                a.approved_at = now_dt
            session.add(a)

            for prod in session.exec(select(Product).where(Product.author_id == a.id)).all():
                prod.status = "Approved"
                prod.is_hidden = False
                if hasattr(prod, "approved_at"):
                    prod.approved_at = now_dt
                session.add(prod)

            session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)


@router.get("/employee-request-delete/{author_id}")
def employee_request_delete(request: Request, author_id: int):
    if not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)
    with Session(engine) as session:
        a = session.get(Author, author_id)
        if a:
            a.book_status = "Pending Deletion"
            session.add(a)
            session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)


@router.get("/employee-logout")
def employee_logout():
    res = RedirectResponse(url="/", status_code=303)
    res.delete_cookie("employee_email")
    return res


@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    return (
        f'<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:50px 15px;"><div style="background:white; padding:30px; border-radius:10px; max-width:400px; margin:auto;">'
        f'<h2 style="text-align:center; margin-top:0;">Reset Password</h2>'
        f'<form action="/forgot-password" method="POST">'
        f'<input type="email" name="email" required style="width:100%; padding:10px; margin:10px 0; box-sizing:border-box;" placeholder="Registered Email">'
        f'<button type="submit" style="background:#e74c3c; color:white; padding:12px; border:none; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">Generate Reset Link</button>'
        f"</form></div></div>{FOOTER}</body></html>"
    )


@router.post("/forgot-password", response_class=HTMLResponse)
def process_forgot_password(request: Request, email: str = Form(...)):
    get_navbar, FOOTER = _shared_ui()
    token = secrets.token_hex(16)
    found = False
    recipient_name = "Partner"
    link = ""
    clean_email = email.strip()

    with Session(engine) as session:
        a = session.exec(select(Author).where(Author.email == clean_email)).first()
        if a:
            a.reset_token = token
            session.add(a)
            session.commit()
            found = True
            recipient_name = a.fullname or "Creator"
            link = f"/reset-password?token={token}&type=author"
        e = session.exec(select(Employee).where(Employee.email == clean_email)).first()
        if e:
            e.reset_token = token
            session.add(e)
            session.commit()
            found = True
            recipient_name = e.fullname or "Staff"
            link = f"/reset-password?token={token}&type=employee"
        cust = session.exec(select(Customer).where(Customer.email == clean_email)).first()
        if cust:
            cust.reset_token = token
            session.add(cust)
            session.commit()
            found = True
            recipient_name = cust.fullname or "Customer"
            link = f"/reset-password?token={token}&type=customer"

    if found:
        base_url = str(request.base_url).rstrip("/")
        full_reset_url = f"{base_url}{link}"
        emailed = send_password_reset_email(clean_email, recipient_name, full_reset_url)
        if emailed:
            return (
                f"<html><body style='font-family:Poppins, Arial, sans-serif; text-align:center; background:#f4f4f4; margin:0;'>{get_navbar(request)}"
                f"<div style='padding:60px 15px;'><h2 style='color:#2ecc71;'>📧 Reset Link Sent!</h2>"
                f"<p>Check your inbox at <strong>{clean_email}</strong> for your secure password reset link.</p></div>{FOOTER}</body></html>"
            )
        return (
            f"<html><body style='font-family:Poppins, Arial, sans-serif; text-align:center; background:#f4f4f4; margin:0;'>{get_navbar(request)}"
            f"<div style='padding:60px 15px;'><h2 style='color:#2ecc71;'>Reset Link Ready</h2>"
            f"<a href='{link}' style='background:#3498db; color:white; padding:12px 24px; text-decoration:none; border-radius:6px; font-weight:bold;'>Click to Set New Password</a></div>{FOOTER}</body></html>"
        )
    return HTMLResponse(content=f"<h1>Email not found. <a href='/forgot-password'>Try again</a></h1>{FOOTER}", status_code=404)

@router.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request, token: str, type: str = "author"):
    get_navbar, FOOTER = _shared_ui()
    return (
        f'<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:50px 15px;"><div style="background:white; padding:30px; border-radius:10px; max-width:400px; margin:auto;">'
        f'<h2 style="margin-top:0;">Enter New Password</h2>'
        f'<form action="/reset-password" method="POST">'
        f'<input type="hidden" name="token" value="{token}">'
        f'<input type="hidden" name="type" value="{type}">'
        f'<input type="password" name="new_password" required minlength="6" placeholder="New Password" style="width:100%; padding:10px; margin:10px 0; box-sizing:border-box;">'
        f'<button type="submit" style="background:#2ecc71; color:white; padding:12px; border:none; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">Update Password</button>'
        f"</form></div></div>{FOOTER}</body></html>"
    )


@router.post("/reset-password", response_class=HTMLResponse)
def process_reset_password(request: Request, token: str = Form(...), new_password: str = Form(...), type: str = Form("author")):
    get_navbar, FOOTER = _shared_ui()
    pwd = hash_password(new_password)
    success = False

    with Session(engine) as session:
        if type == "author":
            a = session.exec(select(Author).where(Author.reset_token == token)).first()
            if a:
                a.password = pwd
                a.reset_token = None
                session.add(a)
                session.commit()
                success = True
        elif type == "employee":
            e = session.exec(select(Employee).where(Employee.reset_token == token)).first()
            if e:
                e.password = pwd
                e.must_change_password = False
                e.reset_token = None
                session.add(e)
                session.commit()
                success = True
        elif type == "customer":
            c = session.exec(select(Customer).where(Customer.reset_token == token)).first()
            if c:
                c.password = pwd
                c.reset_token = None
                session.add(c)
                session.commit()
                success = True

    if success:
        login_target = "/customer-login" if type == "customer" else ("/employee-login" if type == "employee" else "/login")
        return (
            f"<html><body style='font-family:Poppins, Arial, sans-serif; text-align:center; background:#f4f4f4; margin:0;'>{get_navbar(request)}"
            f"<div style='padding:60px 15px;'><h1 style='color:#2ecc71;'>Password Updated!</h1>"
            f"<a href='{login_target}' style='background:#3498db; color:white; padding:12px 24px; text-decoration:none; border-radius:6px; font-weight:bold;'>Proceed to Login</a></div>{FOOTER}</body></html>"
        )
    return HTMLResponse(content=f"<h1>Invalid or expired token. <a href='/forgot-password'>Try again</a></h1>{FOOTER}", status_code=400)


@router.get("/scanner", response_class=HTMLResponse)
def scanner_page(request: Request):
    if get_signed_cookie(request, "admin_session") != "true" and not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)

    return """
    <html><head>
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <script src="https://unpkg.com/html5-qrcode"></script>
    <style>
        body { font-family: Poppins, Arial, sans-serif; text-align: center; background: #2c3e50; color: white; margin: 0; padding: 20px; }
        #reader { width: 100%; max-width: 400px; margin: auto; background: white; border-radius: 10px; padding: 10px; }
    </style>
    </head><body>
        <h1>📷 Gophigo Ticket Scanner</h1>
        <div id="reader"></div>
        <script>
            function onScanSuccess(decodedText) {
                html5QrcodeScanner.clear();
                window.location.href = '/verify-ticket?qr_data=' + encodeURIComponent(decodedText);
            }
            let html5QrcodeScanner = new Html5QrcodeScanner("reader", { fps: 10, qrbox: 250 });
            html5QrcodeScanner.render(onScanSuccess);
        </script>
    </body></html>
    """


@router.get("/verify-ticket", response_class=HTMLResponse)
def verify_ticket(request: Request, qr_data: str):
    if get_signed_cookie(request, "admin_session") != "true" and not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)

    try:
        parts = qr_data.split("|")
        event_code = parts[0].replace("EVENT:", "")
        ticket_ref = parts[1].replace("TICKET:", "")
    except Exception:
        return "<h1 style='color:red; text-align:center; padding:50px;'>Invalid QR Code format.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"

    with Session(engine) as session:
        purchase = session.exec(select(Purchase).where(Purchase.reference == ticket_ref)).first()
        if not purchase:
            return "<h1 style='color:red; text-align:center; padding:50px;'>Fake Ticket! Not found.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"
        if purchase.status != "paid":
            return "<h1 style='color:red; text-align:center; padding:50px;'>Unpaid Ticket!</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"
        if purchase.scanned:
            return "<h1 style='color:red; text-align:center; padding:50px;'>ALREADY SCANNED! Ticket already used.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"

        product = session.exec(select(Product).where(Product.title == purchase.book_title)).first()
        if not product or product.product_code != event_code:
            return "<h1 style='color:red; text-align:center; padding:50px;'>Wrong Event! Ticket is for a different event.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"

        purchase.scanned = True
        session.add(purchase)
        session.commit()

        return (
            f"<html><body style='background:#2ecc71; color:white; text-align:center; padding:90px 20px; font-family:Poppins, Arial, sans-serif;'>"
            f"<h1>✅ ENTRY ALLOWED!</h1><h2>{purchase.book_title}</h2>"
            f"<p>Ticket ID: {purchase.reference[:8]}</p>"
            f"<a href='/scanner' style='background:white; color:#2ecc71; padding:14px 28px; text-decoration:none; border-radius:6px; font-weight:bold; font-size:18px; display:inline-block; margin-top:15px;'>Scan Next Guest</a>"
            f"</body></html>"
        )


@router.get("/terms", response_class=HTMLResponse)
def terms_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    return (
        '<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">'
        + get_navbar(request)
        + '<div style="padding: 40px 25px; max-width: 800px; margin: 35px auto; background: white; border-radius: 10px; box-shadow: 0 4px 12px rgba(0,0,0,0.08);">'
        '<h1 style="color: #2c3e50; text-align: center; margin-top:0;">Gophigo Creator &amp; Partner Terms</h1><hr style="border: 1px solid #eee; margin: 20px 0;">'
        '<h3 style="color: #e74c3c;">1. Platform Role</h3><p>Gophigo operates as a digital marketplace, ticketing, and hospitality booking platform. Gophigo is not the publisher, creator, or operator of third-party listings.</p>'
        '<h3 style="color: #e74c3c;">2. Creator &amp; Operator Responsibility</h3><p>By publishing content, events, or hospitality properties, the Partner declares lawful ownership or authorization and bears full legal and operational responsibility to customers.</p>'
        '<h3 style="color: #e74c3c;">3. Prohibited Content</h3><p>Uploading illegal, defamatory, plagiarized, or copyright-infringing material is strictly prohibited.</p>'
        '<h3 style="color: #e74c3c;">4. Indemnification</h3><p>The Partner agrees to indemnify and hold harmless Gophigo from any legal claims, damages, or expenses arising from uploaded content or listed services.</p>'
        '<h3 style="color: #e74c3c;">5. Revenue Split &amp; Payouts</h3><p>Gophigo retains a 50% platform commission on net digital sales after applicable affiliate commissions, crediting 50% to the Partner dashboard.</p>'
        '<h3 style="color: #e74c3c;">6. Governing Law</h3><p>These terms are governed by the laws of the United Republic of Tanzania.</p>'
        '<div style="text-align: center; margin-top: 25px;"><a href="/register" style="background: #3498db; color: white; padding: 11px 22px; text-decoration: none; border-radius: 6px; font-weight:bold;">Back to Registration</a></div></div>'
        + FOOTER
        + "</body></html>"
    )
