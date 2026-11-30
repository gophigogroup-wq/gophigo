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

    with Session(engine) as session:
        authors = session.exec(select(Author)).all()
        products = session.exec(select(Product)).all()
        purchases = session.exec(select(Purchase)).all()
        customers = session.exec(select(Customer)).all()

        author_map = {a.id: a for a in authors}
        customer_map = {c.id: c for c in customers}

        paid_purchases = [
            p for p in purchases
            if str(getattr(p, "status", "")).lower() in ["paid", "completed", "success"]
        ]

        total_sales_count = len(paid_purchases)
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

        pending_kyc_count = sum(1 for a in authors if "pending" in str(getattr(a, "kyc_status", "")).lower())
        active_listings_count = sum(1 for pr in products if str(getattr(pr, "status", "")).lower() == "approved")

        authors_list = []
        for a in authors:
            k_status = getattr(a, "kyc_status", "Pending Verification")
            badge_bg = (
                "#2ecc71"
                if str(k_status).lower() == "verified"
                else ("#e74c3c" if str(k_status).lower() == "suspended" else "#f39c12")
            )
            authors_list.append({
                "id": a.id,
                "name": getattr(a, "fullname", None) or "N/A",
                "email": getattr(a, "email", "N/A"),
                "phone": getattr(a, "phone_number", None) or "N/A",
                "nida": getattr(a, "nida_number", None) or "Not Provided",
                "reg_no": getattr(a, "author_reg_no", None) or "Unassigned",
                "nida_doc_url": getattr(a, "nida_doc_url", None),
                "tin_number": getattr(a, "tin_number", None),
                "tin_doc_url": getattr(a, "tin_doc_url", None),
                "kyc_status": k_status,
                "badge_bg": badge_bg,
            })

        products_list = []
        for pr in products:
            owner = author_map.get(getattr(pr, "author_id", None))
            cat = getattr(pr, "category", "Book")
            loc_info = f" ({pr.region} - {pr.district})" if cat == "Hotel" and getattr(pr, "region", None) else ""
            p_status = getattr(pr, "status", "Pending KYC")
            p_bg = (
                "#2ecc71"
                if str(p_status).lower() == "approved"
                else ("#e74c3c" if str(p_status).lower() == "suspended" else "#f39c12")
            )
            products_list.append({
                "id": pr.id,
                "title": pr.title,
                "category": cat,
                "loc_info": loc_info,
                "owner_name": owner.fullname if owner else "Unknown",
                "price": float(pr.price or 0),
                "status": p_status,
                "badge_bg": p_bg,
            })

        purchases_list = []
        for pur in reversed(purchases[-30:]):
            cust = customer_map.get(getattr(pur, "customer_id", None))
            buyer_label = f"{cust.fullname} ({pur.phone_number or cust.email})" if cust else (pur.phone_number or "Guest")
            purchases_list.append({
                "id": pur.id,
                "item_title": getattr(pur, "book_title", None) or f"Item #{pur.id}",
                "buyer": buyer_label,
                "amount": float(getattr(pur, "amount_paid", 0) or 0),
                "status": getattr(pur, "status", "pending"),
            })

        return templates.TemplateResponse(
            request=request,
            name="dashboards/admin_dashboard.html",
            context={
                "navbar": get_navbar(request),
                "footer": FOOTER,
                "total_sales_count": total_sales_count,
                "gophigo_revenue": gophigo_revenue,
                "author_payouts": author_payouts,
                "affiliate_payouts": affiliate_payouts,
                "pending_kyc_count": pending_kyc_count,
                "active_listings_count": active_listings_count,
                "authors_list": authors_list,
                "products_list": products_list,
                "purchases_list": purchases_list,
            },
        )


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
