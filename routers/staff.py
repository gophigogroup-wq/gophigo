import secrets
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, Employee, Product, Purchase
from security import get_signed_cookie, hash_password, set_signed_cookie, verify_and_upgrade_password

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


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
    get_navbar, FOOTER = _shared_ui()
    return (
        f'<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
        f'<div style="padding:50px 15px;"><div style="background:white; padding:30px; border-radius:10px; max-width:400px; margin:auto; box-shadow:0 4px 12px rgba(0,0,0,0.08);">'
        f'<h2 style="color:#f39c12; text-align:center; margin-top:0;">Staff Login</h2>'
        f'<form action="/employee-login" method="POST">'
        f'<input type="email" name="email" required style="width:100%; padding:10px; margin:8px 0; box-sizing:border-box;" placeholder="Staff Email">'
        f'<input type="password" name="password" required style="width:100%; padding:10px; margin:8px 0 14px; box-sizing:border-box;" placeholder="Password">'
        f'<button type="submit" style="background:#f39c12; color:white; padding:12px; border:none; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">Sign In</button>'
        f'</form>'
        f'<p style="text-align:center; margin-top:15px;"><a href="/forgot-password" style="color:#e74c3c; text-decoration:none;">Forgot Password?</a></p>'
        f'<p style="text-align:center;"><a href="/admin-login" style="color:#2c3e50; text-decoration:none;">Admin Login</a></p>'
        f"</div></div>{FOOTER}</body></html>"
    )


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

        target_status = (
            "Pending Review"
            if e.role == "Reviewer"
            else ("Under Supervisor Review" if e.role == "Supervisor" else "Pending Final Approval")
        )
        books = session.exec(select(Author).where(Author.book_status == target_status)).all()

        rows = ""
        for b in books:
            read_btn = f"<a href='/employee-read/{b.id}' style='background:#9b59b6; color:white; padding:5px 10px; text-decoration:none; border-radius:4px;'>📖 Read</a>"
            if not b.is_read:
                action_btn = "<span style='color:gray; font-style:italic;'>Must Read First</span>"
            elif e.role == "Reviewer":
                action_btn = f"<a href='/employee-forward/{b.id}/Under Supervisor Review' style='background:#3498db; color:white; padding:5px 10px; text-decoration:none; border-radius:4px;'>Send to Supervisor</a>"
            elif e.role == "Supervisor":
                action_btn = f"<a href='/employee-forward/{b.id}/Pending Final Approval' style='background:#3498db; color:white; padding:5px 10px; text-decoration:none; border-radius:4px;'>Send to Approver</a>"
            else:
                action_btn = (
                    f"<a href='/employee-approve/{b.id}' style='background:#2ecc71; color:white; padding:5px 10px; text-decoration:none; border-radius:4px;'>Approve</a> "
                    f"<a href='/employee-request-delete/{b.id}' style='background:#e74c3c; color:white; padding:5px 10px; text-decoration:none; border-radius:4px;'>Request Delete</a>"
                )
            rows += f"<tr><td style='padding:10px;'>{b.id}</td><td style='padding:10px;'><img src='{b.cover_image}' style='width:45px; border-radius:4px;'></td><td style='padding:10px;'>{b.book_title}</td><td style='padding:10px;'>{b.book_status}</td><td style='padding:10px;'>{read_btn}</td><td style='padding:10px;'>{action_btn}</td></tr>"

        if not rows:
            rows = "<tr><td colspan='6' style='padding:15px; color:#777;'>No items waiting in your queue.</td></tr>"

        return (
            f'<html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">{get_navbar(request)}'
            f'<div style="padding:35px 15px; max-width:1000px; margin:auto;">'
            f'<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">'
            f'<h1 style="margin:0; color:#2c3e50;">{e.role} Dashboard</h1>'
            f'<div><a href="/scanner" style="background:#2c3e50; color:#f1c40f; padding:10px 16px; text-decoration:none; border-radius:6px; font-weight:bold; margin-right:8px;">📷 Ticket Scanner</a>'
            f'<a href="/employee-logout" style="background:#e74c3c; color:white; padding:10px 18px; text-decoration:none; border-radius:6px; font-weight:bold;">Sign Out</a></div></div>'
            f"<p>Welcome, <strong>{e.fullname}</strong>.</p>"
            f'<div style="background:white; border-radius:8px; overflow-x:auto; box-shadow:0 4px 10px rgba(0,0,0,0.06);">'
            f'<table style="width:100%; border-collapse:collapse; text-align:left;"><tr style="background:#f39c12; color:white;"><th style="padding:10px;">ID</th><th style="padding:10px;">Cover</th><th style="padding:10px;">Title</th><th style="padding:10px;">Status</th><th style="padding:10px;">Read</th><th style="padding:10px;">Action</th></tr>{rows}</table>'
            f"</div></div>{FOOTER}</body></html>"
        )


@router.get("/employee-read/{author_id}", response_class=HTMLResponse)
def employee_read_book(request: Request, author_id: int):
    if not get_signed_cookie(request, "employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)
    with Session(engine) as session:
        a = session.get(Author, author_id)
        if not a:
            return HTMLResponse(content="<h1>Item not found.</h1>", status_code=404)
        a.is_read = True
        session.add(a)
        session.commit()
        return (
            f"<html><body style='margin:0; height:100vh; display:flex; flex-direction:column;'>"
            f"<div style='background:#1a252f; color:white; padding:14px 20px; display:flex; justify-content:space-between;'>"
            f"<h3 style='margin:0;'>Staff Review — {a.book_title}</h3>"
            f"<a href='/employee-dashboard' style='color:#f39c12; text-decoration:none; font-weight:bold;'>← Back</a></div>"
            f"<iframe src='https://docs.google.com/viewer?url={a.pdf_file}&embedded=true' style='flex:1; border:none; width:100%; height:100vh;'></iframe></body></html>"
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
            a.book_status = "Approved"
            session.add(a)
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
    link = ""
    clean_email = email.strip()

    with Session(engine) as session:
        a = session.exec(select(Author).where(Author.email == clean_email)).first()
        if a:
            a.reset_token = token
            session.add(a)
            session.commit()
            found = True
            link = f"/reset-password?token={token}&type=author"
        e = session.exec(select(Employee).where(Employee.email == clean_email)).first()
        if e:
            e.reset_token = token
            session.add(e)
            session.commit()
            found = True
            link = f"/reset-password?token={token}&type=employee"
        cust = session.exec(select(Customer).where(Customer.email == clean_email)).first()
        if cust:
            cust.reset_token = token
            session.add(cust)
            session.commit()
            found = True
            link = f"/reset-password?token={token}&type=customer"

    if found:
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
