import csv
import io
from collections import defaultdict
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlmodel import Session, select

from database import engine
from models import Author, PayoutRequest, Purchase
from security import get_signed_cookie

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _is_paid(p: Purchase) -> bool:
    return str(getattr(p, "status", "") or "").lower() in ["paid", "completed", "success"]


@router.get("/analytics", response_class=HTMLResponse)
def creator_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()
        paid_orders = [p for p in purchases if _is_paid(p)]

        gross_sales = 0.0
        net_royalty = 0.0
        by_category = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})
        by_item = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            creator_cut = max(0.0, amt - ref_comm) * 0.50

            gross_sales += amt
            net_royalty += creator_cut

            cat = p.format_bought or "Book"
            by_category[cat]["count"] += 1
            by_category[cat]["gross"] += amt
            by_category[cat]["net"] += creator_cut

            title = p.book_title or "Untitled"
            by_item[title]["count"] += 1
            by_item[title]["gross"] += amt
            by_item[title]["net"] += creator_cut

        cat_rows = ""
        for cat, stats in sorted(by_category.items(), key=lambda x: x[1]["gross"], reverse=True):
            cat_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not cat_rows:
            cat_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No completed sales recorded yet.</td></tr>"

        item_rows = ""
        for idx, (title, stats) in enumerate(sorted(by_item.items(), key=lambda x: x[1]["gross"], reverse=True)[:10], start=1):
            item_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{title}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not item_rows:
            item_rows = "<tr><td colspan='5' style='padding:16px; text-align:center; color:#7f8c8d;'>No item performance data yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1020px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📊 Partner Sales &amp; Revenue Analytics</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d; font-size:13.5px;">{author.fullname} • {author.author_reg_no or f'Partner #{author.id}'}</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export CSV Statement</a>
                            <a href="/author-dashboard" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Dashboard</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Completed Orders</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{len(paid_orders)}</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #9b59b6; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Gross Customer Sales</small>
                            <h2 style="margin:6px 0 0; color:#9b59b6;">{gross_sales:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Your Net Royalty (50%)</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{net_royalty:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:22px; overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Revenue by Vertical / Format</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical / Format</th>
                                <th style="padding:10px;">Paid Units</th>
                                <th style="padding:10px;">Gross Sales</th>
                                <th style="padding:10px;">Net Partner Share</th>
                            </tr>
                            {cat_rows}
                        </table>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Top Performing Listings</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Rank</th>
                                <th style="padding:10px;">Listing Title</th>
                                <th style="padding:10px;">Units Sold</th>
                                <th style="padding:10px;">Gross Revenue</th>
                                <th style="padding:10px;">Net Royalty</th>
                            </tr>
                            {item_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.get("/analytics/export.csv")
def export_creator_csv(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date (UTC)", "Reference", "Item Title", "Category", "Tier", "Status", "Gross Paid (TZS)", "Affiliate Cut (TZS)", "Net Royalty 50% (TZS)"])

        for p in purchases:
            if not _is_paid(p):
                continue
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            net_cut = max(0.0, amt - ref_comm) * 0.50
            dt = p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else ""
            writer.writerow([dt, p.reference or "", p.book_title, p.format_bought, p.supporter_tier or "Standard", p.status, f"{amt:.2f}", f"{ref_comm:.2f}", f"{net_cut:.2f}"])

        buf.seek(0)
        filename = f"gophigo_sales_{author.author_reg_no or author.id}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )


@router.get("/admin/analytics", response_class=HTMLResponse)
def admin_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    from fastpai import LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        purchases = session.exec(select(Purchase).order_by(Purchase.id.desc())).all()
        paid_orders = [p for p in purchases if _is_paid(p)]
        payouts = session.exec(select(PayoutRequest)).all()

        lpp_installments = session.exec(select(LipaPolepoleInstallment)).all()
        paid_lpp = [
            inst for inst in lpp_installments
            if str(getattr(inst, "status", "") or "").lower() in ["paid", "completed", "success"]
        ]
        lpp_plans = session.exec(select(LipaPolepolePlan)).all()

        gross_gmv = 0.0
        affiliate_total = 0.0
        creator_total = 0.0
        platform_net = 0.0
        by_vertical = defaultdict(lambda: {"count": 0, "gmv": 0.0, "platform": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            rem = max(0.0, amt - ref_comm)
            cat = p.format_bought or "Book"

            if getattr(p, "partner_share", None) and float(p.partner_share) > 0:
                c_share = float(p.partner_share)
                p_share = float(getattr(p, "gophigo_fee", 0.0) or max(0.0, rem - c_share))
            elif cat.lower() in ["hotel", "ticket", "busticket", "bus"]:
                p_share = round(rem * 0.05, 2)
                c_share = round(rem - p_share, 2)
            else:
                c_share = rem * 0.50
                p_share = rem * 0.50

            gross_gmv += amt
            affiliate_total += ref_comm
            creator_total += c_share
            platform_net += p_share

            by_vertical[cat]["count"] += 1
            by_vertical[cat]["gmv"] += amt
            by_vertical[cat]["platform"] += p_share

        if paid_lpp:
            for inst in paid_lpp:
                amt = float(inst.amount or 0.0)
                p_share = float(getattr(inst, "gophigo_fee", 0.0) or round(amt * 0.05, 2))
                c_share = float(getattr(inst, "organizer_share", 0.0) or round(amt - p_share, 2))

                gross_gmv += amt
                creator_total += c_share
                platform_net += p_share

                by_vertical["LipaPolepole"]["count"] += 1
                by_vertical["LipaPolepole"]["gmv"] += amt
                by_vertical["LipaPolepole"]["platform"] += p_share
        else:
            # Fallback iwapo malipo yameingia kwenye Plan lakini installment haikusajiliwa
            for pl in lpp_plans:
                amt = float(getattr(pl, "amount_paid", 0.0) or 0.0)
                if amt > 0:
                    p_share = round(amt * 0.05, 2)
                    c_share = round(amt - p_share, 2)
                    gross_gmv += amt
                    creator_total += c_share
                    platform_net += p_share
                    by_vertical["LipaPolepole"]["count"] += 1
                    by_vertical["LipaPolepole"]["gmv"] += amt
                    by_vertical["LipaPolepole"]["platform"] += p_share

        settled_payouts = sum(r.amount for r in payouts if r.status == "Paid")

        vert_rows = ""
        for cat, stats in sorted(by_vertical.items(), key=lambda x: x[1]["gmv"], reverse=True):
            vert_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gmv']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['platform']:,.0f} TZS</td>
            </tr>
            """
        if not vert_rows:
            vert_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No paid transactions yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1100px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📈 Executive Financial &amp; Tax Intelligence</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d;">Platform GMV, Partner Liabilities &amp; Net Retained Revenue</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/admin/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export Full Ledger CSV</a>
                            <a href="/admin" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Admin Center</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Platform GMV</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{gross_gmv:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">GOPHIGO Retained Margin</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{platform_net:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #f39c12; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Creator Royalties Earned</small>
                            <h2 style="margin:6px 0 0; color:#f39c12;">{creator_total:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #8e44ad; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Affiliates &amp; Settled Payouts</small>
                            <h2 style="margin:6px 0 0; color:#8e44ad;">{affiliate_total + settled_payouts:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">GMV &amp; Net Margin by Business Vertical</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical</th>
                                <th style="padding:10px;">Paid Transactions</th>
                                <th style="padding:10px;">Gross GMV</th>
                                <th style="padding:10px;">GOPHIGO Net Share</th>
                            </tr>
                            {vert_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )

import csv
import io
from collections import defaultdict
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlmodel import Session, select

from database import engine
from models import Author, PayoutRequest, Purchase
from security import get_signed_cookie

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _is_paid(p: Purchase) -> bool:
    return str(getattr(p, "status", "") or "").lower() in ["paid", "completed", "success"]


@router.get("/analytics", response_class=HTMLResponse)
def creator_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()
        paid_orders = [p for p in purchases if _is_paid(p)]

        gross_sales = 0.0
        net_royalty = 0.0
        by_category = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})
        by_item = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            creator_cut = max(0.0, amt - ref_comm) * 0.50

            gross_sales += amt
            net_royalty += creator_cut

            cat = p.format_bought or "Book"
            by_category[cat]["count"] += 1
            by_category[cat]["gross"] += amt
            by_category[cat]["net"] += creator_cut

            title = p.book_title or "Untitled"
            by_item[title]["count"] += 1
            by_item[title]["gross"] += amt
            by_item[title]["net"] += creator_cut

        cat_rows = ""
        for cat, stats in sorted(by_category.items(), key=lambda x: x[1]["gross"], reverse=True):
            cat_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not cat_rows:
            cat_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No completed sales recorded yet.</td></tr>"

        item_rows = ""
        for idx, (title, stats) in enumerate(sorted(by_item.items(), key=lambda x: x[1]["gross"], reverse=True)[:10], start=1):
            item_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{title}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not item_rows:
            item_rows = "<tr><td colspan='5' style='padding:16px; text-align:center; color:#7f8c8d;'>No item performance data yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1020px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📊 Partner Sales &amp; Revenue Analytics</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d; font-size:13.5px;">{author.fullname} • {author.author_reg_no or f'Partner #{author.id}'}</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export CSV Statement</a>
                            <a href="/author-dashboard" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Dashboard</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Completed Orders</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{len(paid_orders)}</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #9b59b6; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Gross Customer Sales</small>
                            <h2 style="margin:6px 0 0; color:#9b59b6;">{gross_sales:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Your Net Royalty (50%)</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{net_royalty:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:22px; overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Revenue by Vertical / Format</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical / Format</th>
                                <th style="padding:10px;">Paid Units</th>
                                <th style="padding:10px;">Gross Sales</th>
                                <th style="padding:10px;">Net Partner Share</th>
                            </tr>
                            {cat_rows}
                        </table>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Top Performing Listings</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Rank</th>
                                <th style="padding:10px;">Listing Title</th>
                                <th style="padding:10px;">Units Sold</th>
                                <th style="padding:10px;">Gross Revenue</th>
                                <th style="padding:10px;">Net Royalty</th>
                            </tr>
                            {item_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.get("/analytics/export.csv")
def export_creator_csv(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date (UTC)", "Reference", "Item Title", "Category", "Tier", "Status", "Gross Paid (TZS)", "Affiliate Cut (TZS)", "Net Royalty 50% (TZS)"])

        for p in purchases:
            if not _is_paid(p):
                continue
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            net_cut = max(0.0, amt - ref_comm) * 0.50
            dt = p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else ""
            writer.writerow([dt, p.reference or "", p.book_title, p.format_bought, p.supporter_tier or "Standard", p.status, f"{amt:.2f}", f"{ref_comm:.2f}", f"{net_cut:.2f}"])

        buf.seek(0)
        filename = f"gophigo_sales_{author.author_reg_no or author.id}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )


@router.get("/admin/analytics", response_class=HTMLResponse)
def admin_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    from fastpai import LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        purchases = session.exec(select(Purchase).order_by(Purchase.id.desc())).all()
        paid_orders = [p for p in purchases if _is_paid(p)]
        payouts = session.exec(select(PayoutRequest)).all()

        lpp_installments = session.exec(select(LipaPolepoleInstallment)).all()
        paid_lpp = [
            inst for inst in lpp_installments
            if str(getattr(inst, "status", "") or "").lower() in ["paid", "completed", "success"]
        ]
        lpp_plans = session.exec(select(LipaPolepolePlan)).all()

        gross_gmv = 0.0
        affiliate_total = 0.0
        creator_total = 0.0
        platform_net = 0.0
        by_vertical = defaultdict(lambda: {"count": 0, "gmv": 0.0, "platform": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            rem = max(0.0, amt - ref_comm)
            cat = p.format_bought or "Book"

            if getattr(p, "partner_share", None) and float(p.partner_share) > 0:
                c_share = float(p.partner_share)
                p_share = float(getattr(p, "gophigo_fee", 0.0) or max(0.0, rem - c_share))
            elif cat.lower() in ["hotel", "ticket", "busticket", "bus"]:
                p_share = round(rem * 0.05, 2)
                c_share = round(rem - p_share, 2)
            else:
                c_share = rem * 0.50
                p_share = rem * 0.50

            gross_gmv += amt
            affiliate_total += ref_comm
            creator_total += c_share
            platform_net += p_share

            by_vertical[cat]["count"] += 1
            by_vertical[cat]["gmv"] += amt
            by_vertical[cat]["platform"] += p_share

        if paid_lpp:
            for inst in paid_lpp:
                amt = float(inst.amount or 0.0)
                p_share = float(getattr(inst, "gophigo_fee", 0.0) or round(amt * 0.05, 2))
                c_share = float(getattr(inst, "organizer_share", 0.0) or round(amt - p_share, 2))

                gross_gmv += amt
                creator_total += c_share
                platform_net += p_share

                by_vertical["LipaPolepole"]["count"] += 1
                by_vertical["LipaPolepole"]["gmv"] += amt
                by_vertical["LipaPolepole"]["platform"] += p_share
        else:
            # Fallback iwapo malipo yameingia kwenye Plan lakini installment haikusajiliwa
            for pl in lpp_plans:
                amt = float(getattr(pl, "amount_paid", 0.0) or 0.0)
                if amt > 0:
                    p_share = round(amt * 0.05, 2)
                    c_share = round(amt - p_share, 2)
                    gross_gmv += amt
                    creator_total += c_share
                    platform_net += p_share
                    by_vertical["LipaPolepole"]["count"] += 1
                    by_vertical["LipaPolepole"]["gmv"] += amt
                    by_vertical["LipaPolepole"]["platform"] += p_share

        settled_payouts = sum(r.amount for r in payouts if r.status == "Paid")

        vert_rows = ""
        for cat, stats in sorted(by_vertical.items(), key=lambda x: x[1]["gmv"], reverse=True):
            vert_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gmv']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['platform']:,.0f} TZS</td>
            </tr>
            """
        if not vert_rows:
            vert_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No paid transactions yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1100px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📈 Executive Financial &amp; Tax Intelligence</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d;">Platform GMV, Partner Liabilities &amp; Net Retained Revenue</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/admin/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export Full Ledger CSV</a>
                            <a href="/admin" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Admin Center</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Platform GMV</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{gross_gmv:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">GOPHIGO Retained Margin</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{platform_net:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #f39c12; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Creator Royalties Earned</small>
                            <h2 style="margin:6px 0 0; color:#f39c12;">{creator_total:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #8e44ad; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Affiliates &amp; Settled Payouts</small>
                            <h2 style="margin:6px 0 0; color:#8e44ad;">{affiliate_total + settled_payouts:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">GMV &amp; Net Margin by Business Vertical</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical</th>
                                <th style="padding:10px;">Paid Transactions</th>
                                <th style="padding:10px;">Gross GMV</th>
                                <th style="padding:10px;">GOPHIGO Net Share</th>
                            </tr>
                            {vert_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )
import csv
import io
from collections import defaultdict
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlmodel import Session, select

from database import engine
from models import Author, PayoutRequest, Purchase
from security import get_signed_cookie

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _is_paid(p: Purchase) -> bool:
    return str(getattr(p, "status", "") or "").lower() in ["paid", "completed", "success"]


@router.get("/analytics", response_class=HTMLResponse)
def creator_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()
        paid_orders = [p for p in purchases if _is_paid(p)]

        gross_sales = 0.0
        net_royalty = 0.0
        by_category = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})
        by_item = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            creator_cut = max(0.0, amt - ref_comm) * 0.50

            gross_sales += amt
            net_royalty += creator_cut

            cat = p.format_bought or "Book"
            by_category[cat]["count"] += 1
            by_category[cat]["gross"] += amt
            by_category[cat]["net"] += creator_cut

            title = p.book_title or "Untitled"
            by_item[title]["count"] += 1
            by_item[title]["gross"] += amt
            by_item[title]["net"] += creator_cut

        cat_rows = ""
        for cat, stats in sorted(by_category.items(), key=lambda x: x[1]["gross"], reverse=True):
            cat_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not cat_rows:
            cat_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No completed sales recorded yet.</td></tr>"

        item_rows = ""
        for idx, (title, stats) in enumerate(sorted(by_item.items(), key=lambda x: x[1]["gross"], reverse=True)[:10], start=1):
            item_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{title}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not item_rows:
            item_rows = "<tr><td colspan='5' style='padding:16px; text-align:center; color:#7f8c8d;'>No item performance data yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1020px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📊 Partner Sales &amp; Revenue Analytics</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d; font-size:13.5px;">{author.fullname} • {author.author_reg_no or f'Partner #{author.id}'}</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export CSV Statement</a>
                            <a href="/author-dashboard" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Dashboard</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Completed Orders</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{len(paid_orders)}</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #9b59b6; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Gross Customer Sales</small>
                            <h2 style="margin:6px 0 0; color:#9b59b6;">{gross_sales:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Your Net Royalty (50%)</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{net_royalty:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:22px; overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Revenue by Vertical / Format</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical / Format</th>
                                <th style="padding:10px;">Paid Units</th>
                                <th style="padding:10px;">Gross Sales</th>
                                <th style="padding:10px;">Net Partner Share</th>
                            </tr>
                            {cat_rows}
                        </table>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Top Performing Listings</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Rank</th>
                                <th style="padding:10px;">Listing Title</th>
                                <th style="padding:10px;">Units Sold</th>
                                <th style="padding:10px;">Gross Revenue</th>
                                <th style="padding:10px;">Net Royalty</th>
                            </tr>
                            {item_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.get("/analytics/export.csv")
def export_creator_csv(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date (UTC)", "Reference", "Item Title", "Category", "Tier", "Status", "Gross Paid (TZS)", "Affiliate Cut (TZS)", "Net Royalty 50% (TZS)"])

        for p in purchases:
            if not _is_paid(p):
                continue
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            net_cut = max(0.0, amt - ref_comm) * 0.50
            dt = p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else ""
            writer.writerow([dt, p.reference or "", p.book_title, p.format_bought, p.supporter_tier or "Standard", p.status, f"{amt:.2f}", f"{ref_comm:.2f}", f"{net_cut:.2f}"])

        buf.seek(0)
        filename = f"gophigo_sales_{author.author_reg_no or author.id}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )


@router.get("/admin/analytics", response_class=HTMLResponse)
def admin_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    from fastpai import LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        purchases = session.exec(select(Purchase).order_by(Purchase.id.desc())).all()
        paid_orders = [p for p in purchases if _is_paid(p)]
        payouts = session.exec(select(PayoutRequest)).all()

        lpp_installments = session.exec(select(LipaPolepoleInstallment)).all()
        paid_lpp = [
            inst for inst in lpp_installments
            if str(getattr(inst, "status", "") or "").lower() in ["paid", "completed", "success"]
        ]
        lpp_plans = session.exec(select(LipaPolepolePlan)).all()

        gross_gmv = 0.0
        affiliate_total = 0.0
        creator_total = 0.0
        platform_net = 0.0
        by_vertical = defaultdict(lambda: {"count": 0, "gmv": 0.0, "platform": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            rem = max(0.0, amt - ref_comm)
            cat = p.format_bought or "Book"

            if getattr(p, "partner_share", None) and float(p.partner_share) > 0:
                c_share = float(p.partner_share)
                p_share = float(getattr(p, "gophigo_fee", 0.0) or max(0.0, rem - c_share))
            elif cat.lower() in ["hotel", "ticket", "busticket", "bus"]:
                p_share = round(rem * 0.05, 2)
                c_share = round(rem - p_share, 2)
            else:
                c_share = rem * 0.50
                p_share = rem * 0.50

            gross_gmv += amt
            affiliate_total += ref_comm
            creator_total += c_share
            platform_net += p_share

            by_vertical[cat]["count"] += 1
            by_vertical[cat]["gmv"] += amt
            by_vertical[cat]["platform"] += p_share

        if paid_lpp:
            for inst in paid_lpp:
                amt = float(inst.amount or 0.0)
                p_share = float(getattr(inst, "gophigo_fee", 0.0) or round(amt * 0.05, 2))
                c_share = float(getattr(inst, "organizer_share", 0.0) or round(amt - p_share, 2))

                gross_gmv += amt
                creator_total += c_share
                platform_net += p_share

                by_vertical["LipaPolepole"]["count"] += 1
                by_vertical["LipaPolepole"]["gmv"] += amt
                by_vertical["LipaPolepole"]["platform"] += p_share
        else:
            # Fallback iwapo malipo yameingia kwenye Plan lakini installment haikusajiliwa
            for pl in lpp_plans:
                amt = float(getattr(pl, "amount_paid", 0.0) or 0.0)
                if amt > 0:
                    p_share = round(amt * 0.05, 2)
                    c_share = round(amt - p_share, 2)
                    gross_gmv += amt
                    creator_total += c_share
                    platform_net += p_share
                    by_vertical["LipaPolepole"]["count"] += 1
                    by_vertical["LipaPolepole"]["gmv"] += amt
                    by_vertical["LipaPolepole"]["platform"] += p_share

        settled_payouts = sum(r.amount for r in payouts if r.status == "Paid")

        vert_rows = ""
        for cat, stats in sorted(by_vertical.items(), key=lambda x: x[1]["gmv"], reverse=True):
            vert_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gmv']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['platform']:,.0f} TZS</td>
            </tr>
            """
        if not vert_rows:
            vert_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No paid transactions yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1100px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📈 Executive Financial &amp; Tax Intelligence</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d;">Platform GMV, Partner Liabilities &amp; Net Retained Revenue</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/admin/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export Full Ledger CSV</a>
                            <a href="/admin" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Admin Center</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Platform GMV</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{gross_gmv:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">GOPHIGO Retained Margin</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{platform_net:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #f39c12; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Creator Royalties Earned</small>
                            <h2 style="margin:6px 0 0; color:#f39c12;">{creator_total:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #8e44ad; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Affiliates &amp; Settled Payouts</small>
                            <h2 style="margin:6px 0 0; color:#8e44ad;">{affiliate_total + settled_payouts:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">GMV &amp; Net Margin by Business Vertical</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical</th>
                                <th style="padding:10px;">Paid Transactions</th>
                                <th style="padding:10px;">Gross GMV</th>
                                <th style="padding:10px;">GOPHIGO Net Share</th>
                            </tr>
                            {vert_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )
import csv
import io
from collections import defaultdict
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlmodel import Session, select

from database import engine
from models import Author, PayoutRequest, Purchase
from security import get_signed_cookie

router = APIRouter()


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _is_paid(p: Purchase) -> bool:
    return str(getattr(p, "status", "") or "").lower() in ["paid", "completed", "success"]


@router.get("/analytics", response_class=HTMLResponse)
def creator_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()
        paid_orders = [p for p in purchases if _is_paid(p)]

        gross_sales = 0.0
        net_royalty = 0.0
        by_category = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})
        by_item = defaultdict(lambda: {"count": 0, "gross": 0.0, "net": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            creator_cut = max(0.0, amt - ref_comm) * 0.50

            gross_sales += amt
            net_royalty += creator_cut

            cat = p.format_bought or "Book"
            by_category[cat]["count"] += 1
            by_category[cat]["gross"] += amt
            by_category[cat]["net"] += creator_cut

            title = p.book_title or "Untitled"
            by_item[title]["count"] += 1
            by_item[title]["gross"] += amt
            by_item[title]["net"] += creator_cut

        cat_rows = ""
        for cat, stats in sorted(by_category.items(), key=lambda x: x[1]["gross"], reverse=True):
            cat_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not cat_rows:
            cat_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No completed sales recorded yet.</td></tr>"

        item_rows = ""
        for idx, (title, stats) in enumerate(sorted(by_item.items(), key=lambda x: x[1]["gross"], reverse=True)[:10], start=1):
            item_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">{idx}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{title}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gross']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['net']:,.0f} TZS</td>
            </tr>
            """
        if not item_rows:
            item_rows = "<tr><td colspan='5' style='padding:16px; text-align:center; color:#7f8c8d;'>No item performance data yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1020px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📊 Partner Sales &amp; Revenue Analytics</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d; font-size:13.5px;">{author.fullname} • {author.author_reg_no or f'Partner #{author.id}'}</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export CSV Statement</a>
                            <a href="/author-dashboard" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Dashboard</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Completed Orders</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{len(paid_orders)}</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #9b59b6; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Gross Customer Sales</small>
                            <h2 style="margin:6px 0 0; color:#9b59b6;">{gross_sales:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Your Net Royalty (50%)</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{net_royalty:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:22px; overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Revenue by Vertical / Format</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical / Format</th>
                                <th style="padding:10px;">Paid Units</th>
                                <th style="padding:10px;">Gross Sales</th>
                                <th style="padding:10px;">Net Partner Share</th>
                            </tr>
                            {cat_rows}
                        </table>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">Top Performing Listings</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Rank</th>
                                <th style="padding:10px;">Listing Title</th>
                                <th style="padding:10px;">Units Sold</th>
                                <th style="padding:10px;">Gross Revenue</th>
                                <th style="padding:10px;">Net Royalty</th>
                            </tr>
                            {item_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.get("/analytics/export.csv")
def export_creator_csv(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        purchases = session.exec(
            select(Purchase).where(Purchase.author_id == author.id).order_by(Purchase.id.desc())
        ).all()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date (UTC)", "Reference", "Item Title", "Category", "Tier", "Status", "Gross Paid (TZS)", "Affiliate Cut (TZS)", "Net Royalty 50% (TZS)"])

        for p in purchases:
            if not _is_paid(p):
                continue
            amt = float(p.amount_paid or 0.0)
            if amt <= 0:
                amt = float(author.ebook_price if p.format_bought == "Ebook" else author.paperback_price or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            net_cut = max(0.0, amt - ref_comm) * 0.50
            dt = p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else ""
            writer.writerow([dt, p.reference or "", p.book_title, p.format_bought, p.supporter_tier or "Standard", p.status, f"{amt:.2f}", f"{ref_comm:.2f}", f"{net_cut:.2f}"])

        buf.seek(0)
        filename = f"gophigo_sales_{author.author_reg_no or author.id}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )


@router.get("/admin/analytics", response_class=HTMLResponse)
def admin_analytics_page(request: Request):
    get_navbar, FOOTER = _shared_ui()
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    from fastpai import LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        purchases = session.exec(select(Purchase).order_by(Purchase.id.desc())).all()
        paid_orders = [p for p in purchases if _is_paid(p)]
        payouts = session.exec(select(PayoutRequest)).all()

        lpp_installments = session.exec(select(LipaPolepoleInstallment)).all()
        paid_lpp = [
            inst for inst in lpp_installments
            if str(getattr(inst, "status", "") or "").lower() in ["paid", "completed", "success"]
        ]
        lpp_plans = session.exec(select(LipaPolepolePlan)).all()

        gross_gmv = 0.0
        affiliate_total = 0.0
        creator_total = 0.0
        platform_net = 0.0
        by_vertical = defaultdict(lambda: {"count": 0, "gmv": 0.0, "platform": 0.0})

        for p in paid_orders:
            amt = float(p.amount_paid or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            rem = max(0.0, amt - ref_comm)
            cat = p.format_bought or "Book"

            if getattr(p, "partner_share", None) and float(p.partner_share) > 0:
                c_share = float(p.partner_share)
                p_share = float(getattr(p, "gophigo_fee", 0.0) or max(0.0, rem - c_share))
            elif cat.lower() in ["hotel", "ticket", "busticket", "bus"]:
                p_share = round(rem * 0.05, 2)
                c_share = round(rem - p_share, 2)
            else:
                c_share = rem * 0.50
                p_share = rem * 0.50

            gross_gmv += amt
            affiliate_total += ref_comm
            creator_total += c_share
            platform_net += p_share

            by_vertical[cat]["count"] += 1
            by_vertical[cat]["gmv"] += amt
            by_vertical[cat]["platform"] += p_share

        if paid_lpp:
            for inst in paid_lpp:
                amt = float(inst.amount or 0.0)
                p_share = float(getattr(inst, "gophigo_fee", 0.0) or round(amt * 0.05, 2))
                c_share = float(getattr(inst, "organizer_share", 0.0) or round(amt - p_share, 2))

                gross_gmv += amt
                creator_total += c_share
                platform_net += p_share

                by_vertical["LipaPolepole"]["count"] += 1
                by_vertical["LipaPolepole"]["gmv"] += amt
                by_vertical["LipaPolepole"]["platform"] += p_share
        else:
            # Fallback iwapo malipo yameingia kwenye Plan lakini installment haikusajiliwa
            for pl in lpp_plans:
                amt = float(getattr(pl, "amount_paid", 0.0) or 0.0)
                if amt > 0:
                    p_share = round(amt * 0.05, 2)
                    c_share = round(amt - p_share, 2)
                    gross_gmv += amt
                    creator_total += c_share
                    platform_net += p_share
                    by_vertical["LipaPolepole"]["count"] += 1
                    by_vertical["LipaPolepole"]["gmv"] += amt
                    by_vertical["LipaPolepole"]["platform"] += p_share

        settled_payouts = sum(r.amount for r in payouts if r.status == "Paid")

        vert_rows = ""
        for cat, stats in sorted(by_vertical.items(), key=lambda x: x[1]["gmv"], reverse=True):
            vert_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{cat}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['count']}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{stats['gmv']:,.0f} TZS</td>
                <td style="padding:10px; border-bottom:1px solid #eee; color:#2ecc71; font-weight:bold;">{stats['platform']:,.0f} TZS</td>
            </tr>
            """
        if not vert_rows:
            vert_rows = "<tr><td colspan='4' style='padding:16px; text-align:center; color:#7f8c8d;'>No paid transactions yet.</td></tr>"

        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:1100px; margin:30px auto; padding:0 15px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px;">
                        <div>
                            <h1 style="margin:0; color:#2c3e50; font-size:24px;">📈 Executive Financial &amp; Tax Intelligence</h1>
                            <p style="margin:4px 0 0; color:#7f8c8d;">Platform GMV, Partner Liabilities &amp; Net Retained Revenue</p>
                        </div>
                        <div style="display:flex; gap:10px; flex-wrap:wrap;">
                            <a href="/admin/analytics/export.csv" style="background:#2ecc71; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">⬇️ Export Full Ledger CSV</a>
                            <a href="/admin" style="background:#2c3e50; color:white; padding:10px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Admin Center</a>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:14px; margin-bottom:24px;">
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #3498db; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Total Platform GMV</small>
                            <h2 style="margin:6px 0 0; color:#2c3e50;">{gross_gmv:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #2ecc71; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">GOPHIGO Retained Margin</small>
                            <h2 style="margin:6px 0 0; color:#2ecc71;">{platform_net:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #f39c12; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Creator Royalties Earned</small>
                            <h2 style="margin:6px 0 0; color:#f39c12;">{creator_total:,.0f} TZS</h2>
                        </div>
                        <div style="background:white; padding:18px; border-radius:10px; border-left:5px solid #8e44ad; box-shadow:0 3px 10px rgba(0,0,0,0.05);">
                            <small style="color:#7f8c8d; font-weight:600;">Affiliates &amp; Settled Payouts</small>
                            <h2 style="margin:6px 0 0; color:#8e44ad;">{affiliate_total + settled_payouts:,.0f} TZS</h2>
                        </div>
                    </div>

                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); overflow-x:auto;">
                        <h3 style="margin:0 0 12px; color:#2c3e50;">GMV &amp; Net Margin by Business Vertical</h3>
                        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                            <tr style="background:#2c3e50; color:white;">
                                <th style="padding:10px;">Vertical</th>
                                <th style="padding:10px;">Paid Transactions</th>
                                <th style="padding:10px;">Gross GMV</th>
                                <th style="padding:10px;">GOPHIGO Net Share</th>
                            </tr>
                            {vert_rows}
                        </table>
                    </div>
                </div>
                {FOOTER}
            </body></html>
            """
        )

@router.get("/admin/analytics/export.csv")
def export_admin_ledger_csv(request: Request):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse(url="/admin-login", status_code=303)

    from fastpai import LipaPolepoleEvent, LipaPolepoleInstallment, LipaPolepolePlan

    with Session(engine) as session:
        purchases = session.exec(select(Purchase).order_by(Purchase.id.desc())).all()
        lpp_installments = session.exec(select(LipaPolepoleInstallment).order_by(LipaPolepoleInstallment.id.desc())).all()
        lpp_plans = {p.id: p for p in session.exec(select(LipaPolepolePlan)).all()}
        lpp_events = {e.id: e for e in session.exec(select(LipaPolepoleEvent)).all()}

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ID", "Date (UTC)", "Reference", "Snippe Ref", "Author ID", "Customer ID", "Item Title", "Vertical", "Status", "Gross TZS", "Affiliate TZS", "Partner Share TZS", "GOPHIGO Margin TZS"])

        for p in purchases:
            amt = float(p.amount_paid or 0.0)
            ref_comm = float(p.referral_commission or 0.0)
            rem = max(0.0, amt - ref_comm)
            cat = p.format_bought or "Book"
            if getattr(p, "partner_share", None) and float(p.partner_share) > 0:
                c_share = float(p.partner_share)
                p_share = float(getattr(p, "gophigo_fee", 0.0) or max(0.0, rem - c_share))
            elif cat.lower() in ["hotel", "ticket", "busticket", "bus"]:
                p_share = round(rem * 0.05, 2)
                c_share = round(rem - p_share, 2)
            else:
                c_share = rem * 0.50
                p_share = rem * 0.50

            dt = p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else ""
            writer.writerow([p.id, dt, p.reference or "", p.snippe_ref or "", p.author_id, p.customer_id, p.book_title, cat, p.status, f"{amt:.2f}", f"{ref_comm:.2f}", f"{c_share:.2f}", f"{p_share:.2f}"])

        for inst in lpp_installments:
            amt = float(inst.amount or 0.0)
            p_share = float(getattr(inst, "gophigo_fee", 0.0) or round(amt * 0.05, 2))
            c_share = float(getattr(inst, "organizer_share", 0.0) or round(amt - p_share, 2))
            pl = lpp_plans.get(inst.plan_id)
            ev = lpp_events.get(pl.event_id) if pl else None
            title = f"{ev.title if ev else 'LipaPolepole'} ({pl.plan_code if pl else '-'})"
            org_id = ev.organizer_id if ev else 1
            dt = inst.created_at.strftime("%Y-%m-%d %H:%M") if inst.created_at else ""
            writer.writerow([f"LPP-{inst.id}", dt, inst.reference or "", "", org_id, pl.user_id or "", title, "LipaPolepole", inst.status, f"{amt:.2f}", "0.00", f"{c_share:.2f}", f"{p_share:.2f}"])

        buf.seek(0)
        filename = f"gophigo_master_ledger_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
