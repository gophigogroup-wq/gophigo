import secrets
from datetime import datetime
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, Employee, HotelRoom, Product, Purchase
from security import get_signed_cookie, hash_password

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _is_admin(request: Request) -> bool:
    return get_signed_cookie(request, "admin_session") == "true"


@router.get("/admin-login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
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
        },
    )


@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request):
    if not _is_admin(request):
        return RedirectResponse(url="/admin-login", status_code=303)

    get_navbar, FOOTER = _shared_ui()
    from fastpai import LipaPolepoleEvent, LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        authors = session.exec(select(Author)).all()
        products = session.exec(select(Product)).all()
        purchases = session.exec(select(Purchase)).all()
        customers = session.exec(select(Customer)).all()
        lpp_installments = session.exec(select(LipaPolepoleInstallment)).all()
        lpp_plans = {p.id: p for p in session.exec(select(LipaPolepolePlan)).all()}
        lpp_events = {e.id: e for e in session.exec(select(LipaPolepoleEvent)).all()}

        author_map = {a.id: a for a in authors}
        customer_map = {c.id: c for c in customers}

        paid_purchases = [
            p for p in purchases
            if str(getattr(p, "status", "")).lower() in ["paid", "completed", "success"]
        ]
        paid_lpp = [
            inst for inst in lpp_installments
            if str(getattr(inst, "status", "")).lower() in ["paid", "completed", "success"]
        ]

        total_sales_count = len(paid_purchases) + len(paid_lpp)
        gophigo_revenue = 0.0
        author_payouts = 0.0
        affiliate_payouts = 0.0

        for p in paid_purchases:
            amt = float(getattr(p, "amount_paid", 0) or 0)
            if amt <= 0:
                au = author_map.get(getattr(p, "author_id", None))
                if au:
                    fmt = getattr(p, "format_bought", "Ebook")
                    amt = (
                        float(getattr(au, "ebook_price", 0) or 0)
                        if fmt == "Ebook"
                        else float(getattr(au, "paperback_price", 0) or 0)
                    )
            ref_comm = float(getattr(p, "referral_commission", 0) or 0)
            affiliate_payouts += ref_comm
            net_after_ref = max(0.0, amt - ref_comm)
            gophigo_revenue += net_after_ref * 0.5
            author_payouts += net_after_ref * 0.5

        for inst in paid_lpp:
            gophigo_revenue += float(getattr(inst, "gophigo_fee", 0) or (float(inst.amount or 0) * 0.05))
            author_payouts += float(getattr(inst, "organizer_share", 0) or (float(inst.amount or 0) * 0.95))

@router.get("/admin-decision/{entity}/{item_id}/{action}")
def admin_governance_decision(request: Request, entity: str, item_id: int, action: str):
    if not _is_admin(request):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        if entity == "author":
            au = session.get(Author, item_id)
            if au:
                if action == "approve":
                    au.kyc_status = "Verified"
                    if not au.author_reg_no:
                        au.author_reg_no = f"GOP-AUTH-{datetime.now().year}-{au.id:04d}"
                    session.add(au)
                    for prod in session.exec(select(Product).where(Product.author_id == au.id)).all():
                        if prod.status in ["Pending KYC", "Suspended"]:
                            prod.status = "Approved"
                            prod.is_hidden = False
                            session.add(prod)
                elif action == "suspend":
                    au.kyc_status = "Suspended"
                    session.add(au)
                    for prod in session.exec(select(Product).where(Product.author_id == au.id)).all():
                        prod.status = "Suspended"
                        prod.is_hidden = True
                        session.add(prod)
                elif action == "delete":
                    for prod in session.exec(select(Product).where(Product.author_id == au.id)).all():
                        session.delete(prod)
                    session.delete(au)
                session.commit()

        elif entity == "product":
            prod = session.get(Product, item_id)
            if prod:
                if action == "approve":
                    prod.status = "Approved"
                    prod.is_hidden = False
                    session.add(prod)
                elif action == "suspend":
                    prod.status = "Suspended"
                    prod.is_hidden = True
                    session.add(prod)
                elif action == "delete":
                    session.delete(prod)
                session.commit()

        elif entity == "purchase":
            pur = session.get(Purchase, item_id)
            if pur and action == "cancel":
                pur.status = "cancelled"
                if pur.room_id:
                    rm = session.get(HotelRoom, pur.room_id)
                    if rm:
                        rm.available_rooms = min(rm.total_rooms, rm.available_rooms + (pur.rooms_booked or 1))
                        session.add(rm)
                session.add(pur)
                session.commit()

    return RedirectResponse(url="/admin", status_code=303)


@router.get("/admin-toggle-product/{product_id}")
def admin_toggle_product(request: Request, product_id: int, action: str):
    if not _is_admin(request):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        p = session.get(Product, product_id)
        if p:
            p.is_hidden = action == "hide"
            session.add(p)
            session.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.get("/admin-verify-author/{author_id}")
def admin_verify_author(request: Request, author_id: int):
    return RedirectResponse(url=f"/admin-decision/author/{author_id}/approve", status_code=303)


@router.get("/admin-delete-book/{author_id}")
def admin_delete_book(request: Request, author_id: int, action: str):
    if not _is_admin(request):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        a = session.get(Author, author_id)
        if a:
            if action == "hide":
                a.is_hidden = True
            elif action == "unhide":
                a.is_hidden = False
            elif action == "delete":
                a.book_status = "Flagged & Removed"
                a.is_hidden = True
            session.add(a)
            session.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin-create-employee", response_class=HTMLResponse)
def admin_create_employee(request: Request, fullname: str = Form(...), email: str = Form(...), role: str = Form(...)):
    if not _is_admin(request):
        return RedirectResponse(url="/admin-login", status_code=303)

    get_navbar, FOOTER = _shared_ui()
    temp_password = secrets.token_hex(4)

    with Session(engine) as session:
        existing = session.exec(select(Employee).where(Employee.email == email)).first()
        if existing:
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Employee email already exists.</h2><a href='/admin'>Back to Admin</a></div>{FOOTER}",
                status_code=400,
            )
        emp = Employee(
            fullname=fullname,
            email=email,
            password=hash_password(temp_password),
            role=role,
            must_change_password=True,
        )
        session.add(emp)
        session.commit()

    return HTMLResponse(
        content=f"""
        <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
            {get_navbar(request)}
            <div style="padding:50px 15px;">
                <div style="background:white; padding:30px; border-radius:10px; max-width:450px; margin:auto; text-align:center; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
                    <h2 style="color:#2ecc71; margin-top:0;">Employee Created</h2>
                    <p><strong>Name:</strong> {fullname} ({role})</p>
                    <p><strong>Email:</strong> {email}</p>
                    <p><strong>Temporary Password:</strong> <code style="background:#eef2f7; padding:5px 10px; border-radius:4px; font-size:15px;">{temp_password}</code></p>
                    <a href="/admin" style="display:inline-block; margin-top:15px; background:#3498db; color:white; padding:10px 22px; text-decoration:none; border-radius:6px; font-weight:bold;">Back to Admin</a>
                </div>
            </div>
            {FOOTER}
        </body></html>
        """
    )


@router.get("/admin-reports", response_class=HTMLResponse)
def admin_reports(request: Request, period: str = "all"):
    if not _is_admin(request):
        return RedirectResponse(url="/admin-login", status_code=303)

    get_navbar, FOOTER = _shared_ui()

    with Session(engine) as session:
        all_purchases = session.exec(select(Purchase)).all()
        now = datetime.utcnow()
        purchases = []
        for p in all_purchases:
            if str(getattr(p, "status", "")).lower() not in ["paid", "completed", "success"]:
                continue
            created = getattr(p, "created_at", None)
            if period == "today" and created and created.date() != now.date():
                continue
            elif period == "week" and created and (now - created).days > 7:
                continue
            elif period == "month" and created and (now - created).days > 30:
                continue
            purchases.append(p)

        total_sales = len(purchases)
        gross_volume = sum(float(getattr(p, "amount_paid", 0) or 0) for p in purchases)
        total_revenue = sum(
            max(0.0, float(getattr(p, "amount_paid", 0) or 0) - float(getattr(p, "referral_commission", 0) or 0)) * 0.5
            for p in purchases
        )

        rows = ""
        for p in reversed(purchases):
            dt = p.created_at.strftime("%Y-%m-%d %H:%M") if getattr(p, "created_at", None) else "-"
            rows += (
                f"<tr>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{dt}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{(p.reference or '-')[:12]}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{p.book_title}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{p.format_bought}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{float(p.amount_paid or 0):,.0f} TZS</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{p.status}</td>"
                f"</tr>"
            )

        return HTMLResponse(
            content=f"""
            <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="padding:35px 15px; max-width:1100px; margin:auto;">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:20px; flex-wrap:wrap; gap:10px;">
                        <h1 style="color:#2c3e50; margin:0;">Financial &amp; Sales Reports</h1>
                        <a href="/admin" style="background:#2c3e50; color:white; padding:10px 18px; text-decoration:none; border-radius:6px; font-weight:bold;">Back to Admin</a>
                    </div>

                    <div style="margin-bottom:20px; display:flex; gap:10px; flex-wrap:wrap;">
                        <a href="/admin-reports?period=today" style="background:{'#3498db' if period == 'today' else '#95a5a6'}; color:white; padding:8px 16px; text-decoration:none; border-radius:5px;">Today</a>
                        <a href="/admin-reports?period=week" style="background:{'#3498db' if period == 'week' else '#95a5a6'}; color:white; padding:8px 16px; text-decoration:none; border-radius:5px;">This Week</a>
                        <a href="/admin-reports?period=month" style="background:{'#3498db' if period == 'month' else '#95a5a6'}; color:white; padding:8px 16px; text-decoration:none; border-radius:5px;">This Month</a>
                        <a href="/admin-reports?period=all" style="background:{'#3498db' if period == 'all' else '#95a5a6'}; color:white; padding:8px 16px; text-decoration:none; border-radius:5px;">All Time</a>
                    </div>

                    <div style="background:white; padding:20px; border-radius:8px; box-shadow:0 4px 8px rgba(0,0,0,0.06); margin-bottom:20px;">
                        <h3 style="margin-top:0; color:#2c3e50;">Summary</h3>
                        <p style="font-size:16px;"><strong>Paid Transactions:</strong> {total_sales}</p>
                        <p style="font-size:16px;"><strong>Gross Volume:</strong> {gross_volume:,.0f} TZS</p>
                        <p style="font-size:16px; color:#2ecc71;"><strong>Gophigo Net Revenue (50%):</strong> {total_revenue:,.0f} TZS</p>
                    </div>

                    <div style="background:white; padding:15px; border-radius:8px; overflow-x:auto;">
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#34495e; color:white;">
                                <th style="padding:10px;">Date</th>
                                <th style="padding:10px;">Reference</th>
                                <th style="padding:10px;">Item</th>
                                <th style="padding:10px;">Category</th>
                                <th style="padding:10px;">Amount</th>
                                <th style="padding:10px;">Status</th>
                            </tr>
                            {rows or "<tr><td colspan='6' style='padding:15px; color:#777;'>No transactions for this period.</td></tr>"}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.get("/admin-logout")
def admin_logout():
    res = RedirectResponse(url="/admin-login", status_code=303)
    res.delete_cookie("admin_session")
    return res
