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
        for inst in reversed(lpp_installments[-15:]):
             pl = lpp_plans.get(inst.plan_id)
             ev = lpp_events.get(pl.event_id) if pl else None
             ev_name = ev.title if ev else "LipaPolepole"
             plan_code = pl.plan_code if pl else "-"
             buyer_label = f"{pl.customer_name} ({pl.phone_number})" if pl else "LipaPolepole Customer"
             purchases_list.append({
                "id": f"LPP-{inst.id}",
                "item_title": f"🎯 {ev_name} ({plan_code})",
                "buyer": buyer_label,
                "amount": float(inst.amount or 0),
                "status": inst.status or "pending",
            })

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
        employees = session.exec(select(Employee)).all()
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
            cat = (getattr(p, "format_bought", "") or "").lower()
            if cat in ["hotel", "ticket", "busticket", "bus"]:
                gophigo_revenue += net_after_ref * 0.05
                author_payouts += net_after_ref * 0.95
            else:
                gophigo_revenue += net_after_ref * 0.5
                author_payouts += net_after_ref * 0.5

        for inst in paid_lpp:
            gophigo_revenue += float(getattr(inst, "gophigo_fee", 0) or (float(inst.amount or 0) * 0.05))
            author_payouts += float(getattr(inst, "organizer_share", 0) or (float(inst.amount or 0) * 0.95))

        purchases_list = []
        for inst in reversed(lpp_installments[-15:]):
            pl = lpp_plans.get(inst.plan_id)
            ev = lpp_events.get(pl.event_id) if pl else None
            ev_name = ev.title if ev else "LipaPolepole"
            plan_code = pl.plan_code if pl else "-"
            buyer_label = f"{pl.customer_name} ({pl.phone_number})" if pl else "LipaPolepole Customer"
            purchases_list.append({
                "id": f"LPP-{inst.id}",
                "item_title": f"🎯 {ev_name} ({plan_code})",
                "buyer": buyer_label,
                "amount": float(inst.amount or 0),
                "status": inst.status or "pending",
            })

        for p in reversed(purchases[-25:]):
            cust = customer_map.get(getattr(p, "customer_id", None))
            buyer_name = cust.fullname if (cust and cust.fullname) else (getattr(p, "phone_number", None) or "Customer")
            purchases_list.append({
                "id": p.id,
                "item_title": p.book_title,
                "buyer": buyer_name,
                "amount": float(getattr(p, "amount_paid", 0) or 0),
                "status": p.status or "pending",
            })

        return templates.TemplateResponse(
            request=request,
            name="dashboards/admin_dashboard.html",
            context={
                "navbar": get_navbar(request),
                "footer": FOOTER,
                "authors": authors,
                "products": products,
                "customers": customers,
                "employees": employees,
                "purchases": purchases_list,
                "total_sales": total_sales_count,
                "gophigo_revenue": gophigo_revenue,
                "author_payouts": author_payouts,
                "affiliate_payouts": affiliate_payouts,
            },
        )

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
    from fastpai import LipaPolepoleEvent, LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        all_purchases = session.exec(select(Purchase)).all()
        all_lpp = session.exec(select(LipaPolepoleInstallment)).all()
        lpp_plans = {p.id: p for p in session.exec(select(LipaPolepolePlan)).all()}
        lpp_events = {e.id: e for e in session.exec(select(LipaPolepoleEvent)).all()}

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

        lpp_paid = []
        for inst in all_lpp:
            if str(getattr(inst, "status", "")).lower() not in ["paid", "completed", "success"]:
                continue
            created = getattr(inst, "created_at", None)
            if created and getattr(created, "tzinfo", None):
                created = created.replace(tzinfo=None)
            if period == "today" and created and created.date() != now.date():
                continue
            elif period == "week" and created and (now - created).days > 7:
                continue
            elif period == "month" and created and (now - created).days > 30:
                continue
            lpp_paid.append(inst)

        total_sales = len(purchases) + len(lpp_paid)
        gross_volume = sum(float(getattr(p, "amount_paid", 0) or 0) for p in purchases) + sum(
            float(getattr(i, "amount", 0) or 0) for i in lpp_paid
        )
        total_revenue = sum(
            max(0.0, float(getattr(p, "amount_paid", 0) or 0) - float(getattr(p, "referral_commission", 0) or 0)) * 0.5
            for p in purchases
        ) + sum(
            float(getattr(i, "gophigo_fee", 0) or (float(i.amount or 0) * 0.05))
            for i in lpp_paid
        )

        rows = ""
        for inst in reversed(lpp_paid):
            dt = inst.created_at.strftime("%Y-%m-%d %H:%M") if getattr(inst, "created_at", None) else "-"
            pl = lpp_plans.get(inst.plan_id)
            ev = lpp_events.get(pl.event_id) if pl else None
            title = f"🎯 {ev.title if ev else 'LipaPolepole'} ({pl.plan_code if pl else '-'})"
            rows += (
                f"<tr>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{dt}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{(inst.reference or '-')[:16]}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{title}</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>LipaPolepole</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{float(inst.amount or 0):,.0f} TZS</td>"
                f"<td style='padding:9px; border-bottom:1px solid #eee;'>{inst.status}</td>"
                f"</tr>"
            )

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
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1050px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:20px;">
                        <h1 style="margin:0; color:#2c3e50;">📊 GOPHIGO Financial Reports</h1>
                        <div style="display:flex; gap:8px;">
                            <a href="/admin-reports?period=all" style="padding:8px 14px; background:#2c3e50; color:white; text-decoration:none; border-radius:6px;">All Time</a>
                            <a href="/admin-reports?period=today" style="padding:8px 14px; background:#3498db; color:white; text-decoration:none; border-radius:6px;">Today</a>
                            <a href="/admin-reports?period=week" style="padding:8px 14px; background:#3498db; color:white; text-decoration:none; border-radius:6px;">7 Days</a>
                            <a href="/admin-reports?period=month" style="padding:8px 14px; background:#3498db; color:white; text-decoration:none; border-radius:6px;">30 Days</a>
                        </div>
                    </div>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:15px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.06);"><small>Paid Transactions</small><h2 style="margin:6px 0 0;">{total_sales}</h2></div>
                        <div style="background:white; padding:18px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.06);"><small>Gross Volume</small><h2 style="margin:6px 0 0; color:#2ecc71;">{gross_volume:,.0f} TZS</h2></div>
                        <div style="background:white; padding:18px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.06);"><small>GOPHIGO Net Revenue</small><h2 style="margin:6px 0 0; color:#f39c12;">{total_revenue:,.0f} TZS</h2></div>
                    </div>
                    <div style="background:white; padding:20px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.06); overflow-x:auto;">
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;"><th style="padding:10px;">Date</th><th style="padding:10px;">Ref</th><th style="padding:10px;">Item</th><th style="padding:10px;">Category</th><th style="padding:10px;">Amount</th><th style="padding:10px;">Status</th></tr>
                            {rows or "<tr><td colspan='6' style='padding:15px; text-align:center;'>No transactions found.</td></tr>"}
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
