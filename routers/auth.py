import os
from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from database import engine
from models import Author, Customer
from security import (
    hash_password,
    verify_and_upgrade_password,
    set_signed_cookie,
)

router = APIRouter()
templates = Jinja2Templates(directory="templates")

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "gophigo2026")


def _shared_ui():
    # Import lazily from fastpai to avoid circular imports during refactor
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "page_title": "Creator & Partner Login",
            "heading": "Creator & Owner Login",
            "subtitle": "Manage your books, media, event tickets, and hospitality listings.",
            "form_action": "/login",
            "next_url": "",
            "submit_label": "Sign In to Dashboard",
            "footer_prompt": "New creator or business partner?",
            "register_url": "/register",
            "register_label": "Register & Publish",
        },
    )


@router.post("/login")
def process_login(response: Response, email: str = Form(...), password: str = Form(...)):
    _, FOOTER = _shared_ui()
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == email)).first()
        if author:
            is_valid, upgraded_hash = verify_and_upgrade_password(password, author.password)
            if is_valid:
                if upgraded_hash:
                    author.password = upgraded_hash
                    session.add(author)
                    session.commit()
                redirect = RedirectResponse(url="/author-dashboard", status_code=303)
                set_signed_cookie(redirect, "author_email", author.email)
                return redirect
        return HTMLResponse(
            content=f"<h1>Login Failed. <a href='/login'>Try again</a></h1>{FOOTER}",
            status_code=401,
        )


@router.get("/customer-login", response_class=HTMLResponse)
def customer_login_page(request: Request, next: str = "/"):
    get_navbar, FOOTER = _shared_ui()
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "page_title": "Customer Login",
            "heading": "Customer Sign In",
            "subtitle": "Sign in to view your library, tickets, and bookings.",
            "form_action": "/customer-login",
            "next_url": next,
            "submit_label": "Sign In",
            "footer_prompt": "Don't have an account yet?",
            "register_url": f"/customer-register?next={next}",
            "register_label": "Create Account",
        },
    )


@router.post("/customer-login")
def process_customer_login(
    response: Response,
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    _, FOOTER = _shared_ui()
    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == email)).first()
        if c:
            is_valid, upgraded_hash = verify_and_upgrade_password(password, c.password)
            if is_valid:
                if upgraded_hash:
                    c.password = upgraded_hash
                    session.add(c)
                    session.commit()
                res = RedirectResponse(url=next, status_code=303)
                set_signed_cookie(res, "customer_email", c.email)
                return res
        return HTMLResponse(
            content=f"<h1>Login Failed. <a href='/customer-login?next={next}'>Try again</a></h1>{FOOTER}",
            status_code=401,
        )


@router.get("/customer-register", response_class=HTMLResponse)
def customer_register_page(request: Request, next: str = "/"):
    get_navbar, FOOTER = _shared_ui()
    return templates.TemplateResponse(
        request=request,
        name="auth/customer_register.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "next_url": next,
        },
    )


@router.post("/customer-register")
def process_customer_register(
    fullname: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    with Session(engine) as session:
        session.add(Customer(fullname=fullname, email=email, password=hash_password(password)))
        session.commit()
        res = RedirectResponse(url=next, status_code=303)
        set_signed_cookie(res, "customer_email", email)
        return res


@router.post("/admin-login")
def admin_login(response: Response, username: str = Form(...), password: str = Form(...)):
    _, FOOTER = _shared_ui()
    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        res = RedirectResponse(url="/admin", status_code=303)
        set_signed_cookie(res, "admin_session", "true")
        return res
    return HTMLResponse(
        content=f"<h1>Invalid Credentials. <a href='/admin-login'>Try again</a></h1>{FOOTER}",
        status_code=401,
    )
