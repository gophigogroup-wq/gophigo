import os
from fastapi import APIRouter, Form, Request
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
