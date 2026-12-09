import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
import requests
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, BusRoute, Customer, CustomerWallet, Purchase, USSDSession
from security import get_signed_cookie

router = APIRouter()


def _normalize_tz_phone(phone: str) -> str:
    clean = (phone or "").strip().replace(" ", "").replace("+", "")
    if clean.startswith("0") and len(clean) == 10:
        return "255" + clean[1:]
    return clean


def _get_or_create_ussd_customer(session: Session, phone: str, passenger_name: str = "") -> Customer:
    clean_phone = _normalize_tz_phone(phone)
    pseudo_email = f"{clean_phone}@ussd.gophigo.co.tz"
    customer = session.exec(select(Customer).where(Customer.email == pseudo_email)).first()
    if not customer:
        customer = Customer(
            fullname=passenger_name.strip() or f"Abiria {clean_phone[-4:]}",
            email=pseudo_email,
            password=uuid.uuid4().hex,
        )
        session.add(customer)
        session.commit()
        session.refresh(customer)
    elif passenger_name.strip() and customer.fullname != passenger_name.strip():
        customer.fullname = passenger_name.strip()
        session.add(customer)
        session.commit()
    return customer


def _get_or_create_bus_merchant(session: Session) -> Author:
    merchant = session.exec(select(Author).where(Author.email == "buses@gophigo.co.tz")).first()
    if not merchant:
        merchant = Author(
            fullname="Gophigo Bus Ticketing",
            email="buses@gophigo.co.tz",
            password=uuid.uuid4().hex,
            phone_number="255700000000",
            book_title="Regional Bus Tickets",
            ebook_price=0.0,
            paperback_price=0.0,
            book_status="Approved",
        )
        session.add(merchant)
        session.commit()
        session.refresh(merchant)
    return merchant


def _get_available_seat(session: Session, route: BusRoute, travel_date_iso: str) -> str | None:
    """Pick the next unbooked seat, ignoring abandoned 'pending' checkouts older than 15 mins."""
    all_seats = [s.strip() for s in (route.dedicated_seats or "1A,1B,2A,2B,3A,3B").split(",") if s.strip()]
    cutoff_pending = datetime.now(timezone.utc) - timedelta(minutes=15)

    active_bookings = session.exec(
        select(Purchase).where(
            Purchase.bus_route_id == route.id,
            Purchase.travel_date == travel_date_iso,
            Purchase.seat_number != None,
            Purchase.status.in_(["paid", "partially_paid", "pending"]),
        )
    ).all()

    taken_set = set()
    for b in active_bookings:
        if b.status in ("paid", "partially_paid"):
            taken_set.add(b.seat_number)
        elif b.status == "pending":
            created = b.created_at
            if created and created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created and created >= cutoff_pending:
                taken_set.add(b.seat_number)

    for seat in all_seats:
        if seat not in taken_set:
            return seat
    return None


def _parse_departure_utc(travel_date_iso: str, departure_time_str: str | None) -> datetime:
    """Convert YYYY-MM-DD + '06:00 AM' (EAT UTC+3) into UTC datetime."""
    time_part = (departure_time_str or "06:00 AM").strip()
    try:
        local_dt = datetime.strptime(f"{travel_date_iso} {time_part}", "%Y-%m-%d %I:%M %p")
    except ValueError:
        local_dt = datetime.strptime(f"{travel_date_iso} 06:00", "%Y-%m-%d %H:%M")
    return (local_dt - timedelta(hours=3)).replace(tzinfo=timezone.utc)


def _trigger_snippe_ussd_push_sync(
    phone: str, passenger_name: str, email: str, amount: float, description: str, purchase_ref: str
):
    api_key = os.environ.get("SNIPPE_API_KEY")
    if not api_key:
        return False, "SNIPPE_API_KEY missing"

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    parts = (passenger_name or "Abiria Gophigo").strip().split(" ", 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else "Abiria"
    clean_phone = _normalize_tz_phone(phone)

    payload = {
        "phone_number": clean_phone,
        "webhook_url": "https://www.gophigo.co.tz/snippe-webhook",
        "customer": {"firstname": first_name, "lastname": last_name, "email": email},
        "business_name": "Gophigo Tiketi",
        "details": {
            "amount": int(amount),
            "currency": "TZS",
            "description": description[:90],
        },
        "metadata": {"purchase_reference": purchase_ref},
    }

    try:
        res = requests.post("https://api.snippe.sh/v1/payments", json=payload, headers=headers, timeout=15)
        if res.status_code in (200, 201):
            data = res.json()
            snippe_ref = data.get("data", {}).get("reference", "")
            return True, snippe_ref
        return False, res.text
    except Exception as e:
        return False, str(e)


async def _trigger_snippe_ussd_push(
    phone: str, passenger_name: str, email: str, amount: float, description: str, purchase_ref: str
):
    return await asyncio.to_thread(
        _trigger_snippe_ussd_push_sync, phone, passenger_name, email, amount, description, purchase_ref
    )


async def _process_ussd_steps(phone_number: str, raw_steps: list[str]) -> tuple[bool, str]:
    """Unified USSD menu (*148*56*127#): LipaPolepole, Bus Tickets, Wallet & Account."""
    clean_phone = _normalize_tz_phone(phone_number)

    if len(raw_steps) == 0:
        return True, (
            "Karibu GOPHIGO (*148*56*127#)\n"
            "1. LipaPolepole (Lipa Awamu)\n"
            "2. Kata Tiketi ya Basi\n"
            "3. Salio & Tiketi Zangu\n"
            "4. Akaunti Yangu"
        )

    main_choice = raw_steps[0]

    # --- OPTION 3: WALLET & TICKETS ---
    if main_choice == "3":
        with Session(engine) as session:
            customer = _get_or_create_ussd_customer(session, clean_phone)
            wallet = session.exec(
                select(CustomerWallet).where(CustomerWallet.customer_id == customer.id)
            ).first()
            bal = int(wallet.balance) if wallet else 0
            latest = session.exec(
                select(Purchase).where(Purchase.phone_number == clean_phone).order_by(Purchase.id.desc())
            ).first()
            if latest:
                seat_txt = f" Siti {latest.seat_number}" if latest.seat_number else ""
                ticket_info = f"Tiketi: #{latest.reference}{seat_txt} ({latest.status})"
            else:
                ticket_info = "Hakuna tiketi bado."
            return False, f"GOPHIGO Wallet: TZS {bal:,}\n{ticket_info}"

    # --- OPTION 4: MY ACCOUNT ---
    if main_choice == "4":
        with Session(engine) as session:
            customer = _get_or_create_ussd_customer(session, clean_phone)
            return False, f"Akaunti ya GOPHIGO\nJina: {customer.fullname}\nSimu: {clean_phone}"

    # --- OPTION 1: LIPAPOLEPOLE INSTALLMENT TOP-UP ---
    if main_choice == "1":
        with Session(engine) as session:
            booking = session.exec(
                select(Purchase).where(
                    Purchase.phone_number == clean_phone,
                    Purchase.status == "partially_paid",
                ).order_by(Purchase.id.desc())
            ).first()

            if not booking:
                return False, (
                    "Huna deni la LipaPolepole linaloendelea.\n"
                    "Piga *148*56*127# chagua 2 kukata tiketi."
                )

            if len(raw_steps) == 1:
                return True, (
                    f"Oda #{booking.reference}\n"
                    f"{booking.book_title}\n"
                    f"Salio: TZS {booking.balance_due:,.0f}\n"
                    "Weka kiasi cha kulipa:"
                )

            amt_str = raw_steps[1]
            if not amt_str.isdigit() or int(amt_str) < 1000:
                return False, "Kiasi si sahihi (Kima cha chini TZS 1,000)."

            pay_now = min(float(amt_str), float(booking.balance_due))
            customer = session.get(Customer, booking.customer_id)
            ok, info = await _trigger_snippe_ussd_push(
                phone=clean_phone,
                passenger_name=booking.passenger_name or (customer.fullname if customer else "Abiria"),
                email=customer.email if customer else f"{clean_phone}@ussd.gophigo.co.tz",
                amount=pay_now,
                description=f"LipaPolepole #{booking.reference}",
                purchase_ref=booking.reference or str(booking.id),
            )
            if ok:
                if info:
                    booking.snippe_ref = info
                    session.add(booking)
                    session.commit()
                return False, (
                    f"Ombi la kulipa TZS {pay_now:,.0f} kwa oda #{booking.reference} limetumwa.\n"
                    "Weka PIN yako kukamilisha."
                )
            return False, "Mtandao wa malipo una changamoto. Jaribu tena."

    # --- OPTION 2: BUS TICKETING FLOW ---
    if main_choice == "2":
        if len(raw_steps) == 1:
            return True, (
                "Unasafiri kutoka wapi?\n"
                "(Mfano: Kigoma, Dar, Mwanza)"
            )

        origin_input = raw_steps[1]
        if len(raw_steps) == 2:
            if not origin_input:
                return True, "Tafadhali andika mji unaotoka:"
            return True, (
                f"Kutoka: {origin_input.title()}\n"
                "Unakwenda wapi?\n"
                "(Mfano: Dar, Dodoma, Arusha)"
            )

        dest_input = raw_steps[2]
        if len(raw_steps) == 3:
            if not dest_input:
                return True, "Tafadhali andika mji unaokwenda:"
            today_str = datetime.now().strftime("%d/%m")
            tomorrow_str = (datetime.now() + timedelta(days=1)).strftime("%d/%m")
            return True, (
                f"{origin_input.title()} -> {dest_input.title()}\n"
                "Chagua tarehe ya safari:\n"
                f"1. Leo ({today_str})\n"
                f"2. Kesho ({tomorrow_str})\n"
                "Au andika tarehe (DD/MM/YYYY)"
            )

        date_choice = raw_steps[3]
        if date_choice == "1":
            dt_obj = datetime.now()
        elif date_choice == "2":
            dt_obj = datetime.now() + timedelta(days=1)
        else:
            try:
                dt_obj = datetime.strptime(date_choice, "%d/%m/%Y")
            except ValueError:
                return False, "Tarehe si sahihi. Tumia mfumo DD/MM/YYYY (mfano 25/12/2026)."

        if dt_obj.date() < datetime.now().date():
            return False, "Tarehe ya safari imeshapita. Tafadhali chagua tarehe ijayo."

        travel_date_display = dt_obj.strftime("%d/%m/%Y")
        travel_date_iso = dt_obj.strftime("%Y-%m-%d")

        with Session(engine) as session:
            all_routes = session.exec(select(BusRoute).where(BusRoute.is_active == True)).all()
            matched_buses = [
                r for r in all_routes
                if origin_input.lower() in r.origin.lower() and dest_input.lower() in r.destination.lower()
            ][:5]

            if len(raw_steps) == 4:
                if not matched_buses:
                    return False, (
                        f"Samahani, hakuna basi la {origin_input.title()} kwenda {dest_input.title()} kwa sasa.\n"
                        "Piga *148*56*127# kujaribu njia nyingine."
                    )
                lines = [f"Chagua Basi ({travel_date_display}):"]
                for idx, bus in enumerate(matched_buses, start=1):
                    short_name = bus.ussd_short_name or bus.bus_company[:15]
                    lines.append(f"{idx}. {short_name} {bus.departure_time or ''} - {bus.fare:,.0f}")
                return True, "\n".join(lines)

            bus_choice_str = raw_steps[4]
            if not bus_choice_str.isdigit() or not (1 <= int(bus_choice_str) <= len(matched_buses)):
                return False, "Chaguo la basi si sahihi. Tafadhali anza upya."

            selected_bus = matched_buses[int(bus_choice_str) - 1]
            seat = _get_available_seat(session, selected_bus, travel_date_iso)
            if not seat:
                return False, f"Samahani, siti zote za {selected_bus.bus_company} kwa tarehe {travel_date_display} zimejaa."

            if len(raw_steps) == 5:
                return True, (
                    f"{selected_bus.bus_company} (Siti {seat})\n"
                    f"Nauli: TZS {selected_bus.fare:,.0f} ({travel_date_display})\n"
                    "Andika jina kamili la abiria:"
                )

            passenger_name = raw_steps[5].strip().title()
            if len(passenger_name) < 3:
                return False, "Jina la abiria ni fupi mno. Tafadhali anza upya."

            dep_utc = _parse_departure_utc(travel_date_iso, selected_bus.departure_time)
            can_lipapolepole = (dep_utc - datetime.now(timezone.utc)) > timedelta(hours=48)

            if len(raw_steps) == 6:
                if can_lipapolepole:
                    deposit = selected_bus.fare * 0.50
                    return True, (
                        f"Siti {seat} | TZS {selected_bus.fare:,.0f}\n"
                        "Chagua malipo:\n"
                        f"1. Lipa Yote ({selected_bus.fare:,.0f})\n"
                        f"2. LipaPolepole (Kianzio {deposit:,.0f})"
                    )
                return True, (
                    f"Siti {seat} | TZS {selected_bus.fare:,.0f}\n"
                    "1. Lipa Yote\n"
                    "(Safari chini ya saa 48 ni malipo kamili)"
                )

            pay_choice = raw_steps[6]
            is_lp = (pay_choice == "2") and can_lipapolepole
            if pay_choice not in ("1", "2") or (pay_choice == "2" and not can_lipapolepole):
                return False, "Chaguo la malipo si sahihi. Anza upya."

            # Re-verify seat right before creating Purchase to prevent simultaneous double-booking
            final_seat = _get_available_seat(session, selected_bus, travel_date_iso)
            if not final_seat:
                return False, f"Samahani, siti ya mwisho ya {selected_bus.bus_company} imechukuliwa sasa hivi."

            amount_to_charge = round(float(selected_bus.fare) * 0.50, 2) if is_lp else float(selected_bus.fare)
            customer = _get_or_create_ussd_customer(session, clean_phone, passenger_name)
            merchant = _get_or_create_bus_merchant(session)

            purchase_ref = f"GPH-{uuid.uuid4().hex[:6].upper()}"
            ticket_title = f"{selected_bus.bus_company} ({selected_bus.origin} - {selected_bus.destination} | {travel_date_display})"

            purchase = Purchase(
                customer_id=customer.id,
                author_id=selected_bus.author_id or merchant.id,
                book_title=ticket_title,
                format_bought="BusTicket",
                phone_number=clean_phone,
                reference=purchase_ref,
                amount_paid=0.0,
                supporter_tier="Standard",
                status="pending",
                bus_route_id=selected_bus.id,
                passenger_name=passenger_name,
                travel_date=travel_date_iso,
                departure_datetime=dep_utc,
                seat_number=final_seat,
                is_installment=is_lp,
                total_price=float(selected_bus.fare),
                balance_due=float(selected_bus.fare),
                installment_deadline=(dep_utc - timedelta(hours=24)) if is_lp else None,
            )
            session.add(purchase)
            session.commit()

            ok, info = await _trigger_snippe_ussd_push(
                phone=clean_phone,
                passenger_name=passenger_name,
                email=customer.email,
                amount=amount_to_charge,
                description=f"Tiketi #{purchase_ref}: {selected_bus.bus_company} Siti {final_seat}",
                purchase_ref=purchase_ref,
            )

            if ok:
                if info:
                    purchase.snippe_ref = info
                    session.add(purchase)
                    session.commit()

                if is_lp:
                    return False, (
                        f"Oda #{purchase_ref} (Siti {final_seat}) imewekwa!\n"
                        f"Weka PIN kulipa kianzio TZS {amount_to_charge:,.0f}.\n"
                        "Malizia salio saa 24 kabla ya safari au utakatwa 50%."
                    )

                return False, (
                    f"Asante {passenger_name}!\n"
                    f"Ombi la TZS {amount_to_charge:,.0f} ({selected_bus.bus_company}, Siti {final_seat}) limetumwa.\n"
                    "Weka PIN yako kupata tiketi kwa SMS."
                )
            else:
                purchase.status = "failed"
                purchase.seat_number = None
                session.add(purchase)
                session.commit()
                return False, (
                    "Samahani, mtandao wa malipo una changamoto kwa sasa.\n"
                    "Tafadhali jaribu tena baada ya dakika chache."
                )

    return False, "Chaguo si sahihi. Piga *148*56*127# tena."


@router.post("/ussd")
async def ussd_callback(request: Request):
    content_type = (request.headers.get("content-type") or "").lower()

    # 1. Beem Africa JSON USSD Gateway Format (DB-backed session state)
    if "application/json" in content_type:
        body = await request.json()
        command = str(body.get("command") or "initiate").lower()
        msisdn = str(body.get("msisdn") or "")
        session_id = str(body.get("session_id") or msisdn)
        operator = str(body.get("operator") or "")
        payload = body.get("payload") or {}
        user_reply = str(payload.get("response") or "").strip()

        with Session(engine) as session:
            db_sess = session.exec(
                select(USSDSession).where(USSDSession.session_id == session_id)
            ).first()

            if command == "terminate":
                if db_sess:
                    session.delete(db_sess)
                    session.commit()
                return JSONResponse({
                    "msisdn": msisdn,
                    "operator": operator,
                    "session_id": session_id,
                    "command": "terminate",
                    "payload": {"request_id": 99, "request": "Asante kwa kutumia GOPHIGO."},
                })

            if command == "initiate" or not db_sess:
                steps: list[str] = []
                if not db_sess:
                    db_sess = USSDSession(
                        session_id=session_id,
                        msisdn=_normalize_tz_phone(msisdn),
                        operator=operator,
                        current_step="ACTIVE",
                        state_json=json.dumps(steps),
                    )
                else:
                    db_sess.state_json = json.dumps(steps)
                    db_sess.updated_at = datetime.now(timezone.utc)
                session.add(db_sess)
                session.commit()
            else:
                steps = json.loads(db_sess.state_json or "[]")
                if user_reply:
                    steps.append(user_reply)
                db_sess.state_json = json.dumps(steps)
                db_sess.updated_at = datetime.now(timezone.utc)
                session.add(db_sess)
                session.commit()

        is_continue, message_text = await _process_ussd_steps(msisdn, steps)

        if not is_continue:
            with Session(engine) as session:
                db_sess = session.exec(
                    select(USSDSession).where(USSDSession.session_id == session_id)
                ).first()
                if db_sess:
                    session.delete(db_sess)
                    session.commit()

        return JSONResponse({
            "msisdn": msisdn,
            "operator": operator,
            "session_id": session_id,
            "command": "continue" if is_continue else "terminate",
            "payload": {
                "request_id": len(steps),
                "request": message_text,
            },
        })

    # 2. Form-Encoded Format (Simulator / Africa's Talking)
    form = await request.form()
    phone_number = str(form.get("phoneNumber") or "")
    text = str(form.get("text") or "")
    raw_steps = [s.strip() for s in text.split("*")] if text != "" else []
    is_continue, message_text = await _process_ussd_steps(phone_number, raw_steps)
    prefix = "CON " if is_continue else "END "
    return PlainTextResponse(prefix + message_text)


@router.get("/admin/bus-routes", response_class=HTMLResponse)
def manage_bus_routes(request: Request):
    from fastpai import get_navbar, FOOTER
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        routes = session.exec(select(BusRoute)).all()

    rows = ""
    for r in routes:
        rows += f"""
        <tr>
            <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{r.bus_company}</strong></td>
            <td style="padding:10px; border-bottom:1px solid #eee;">{r.origin} → {r.destination}</td>
            <td style="padding:10px; border-bottom:1px solid #eee;">TZS {r.fare:,.0f}</td>
            <td style="padding:10px; border-bottom:1px solid #eee;">{r.departure_time or '06:00 AM'}</td>
            <td style="padding:10px; border-bottom:1px solid #eee;"><code>{r.dedicated_seats or '1A,1B,2A,2B'}</code></td>
            <td style="padding:10px; border-bottom:1px solid #eee;">
                <form action="/admin/bus-routes/delete/{r.id}" method="POST" style="margin:0;">
                    <button type="submit" style="background:#e74c3c; color:white; border:none; padding:5px 10px; border-radius:4px; cursor:pointer;">Delete</button>
                </form>
            </td>
        </tr>
        """

    return f"""
    <html>
    <head><title>Manage USSD Bus Routes — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:920px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <h2 style="margin:0; color:#2c3e50;">🚌 Partner Bus Routes (*148*56*127# USSD)</h2>
                    <a href="/ussd-simulator" style="background:#1e272e; color:#f1c40f; padding:8px 14px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13px;">📱 Open Kitochi Simulator</a>
                </div>
                <form action="/admin/bus-routes/add" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(160px, 1fr)); gap:10px; margin-top:16px;">
                    <input type="text" name="bus_company" placeholder="Bus Name (e.g. Abood Bus Service)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="origin" placeholder="From (e.g. Kigoma)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="destination" placeholder="To (e.g. Dar es Salaam)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="fare" placeholder="Fare TZS (e.g. 50000)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="departure_time" placeholder="Time (e.g. 06:00 AM)" value="06:00 AM" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="dedicated_seats" placeholder="Seats (e.g. 1A,1B,2A,2B)" value="1A,1B,2A,2B,3A,3B" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:10px; border-radius:6px; font-weight:bold; cursor:pointer;">+ Add Bus</button>
                </form>
            </div>
            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Bus Company</th>
                            <th style="padding:10px;">Route</th>
                            <th style="padding:10px;">Fare</th>
                            <th style="padding:10px;">Departure</th>
                            <th style="padding:10px;">Locked Seats</th>
                            <th style="padding:10px;">Action</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="6" style="padding:20px; text-align:center; color:#7f8c8d;">No bus routes added yet.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@router.post("/admin/bus-routes/add")
def add_bus_route(
    request: Request,
    bus_company: str = Form(...),
    origin: str = Form(...),
    destination: str = Form(...),
    fare: float = Form(...),
    departure_time: str = Form("06:00 AM"),
    dedicated_seats: str = Form("1A,1B,2A,2B,3A,3B"),
):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        session.add(
            BusRoute(
                bus_company=bus_company.strip(),
                ussd_short_name=bus_company.strip()[:14],
                origin=origin.strip().title(),
                destination=destination.strip().title(),
                fare=fare,
                departure_time=departure_time.strip(),
                dedicated_seats=dedicated_seats.strip().upper(),
            )
        )
        session.commit()
    return RedirectResponse(url="/admin/bus-routes", status_code=303)


@router.post("/admin/bus-routes/delete/{route_id}")
def delete_bus_route(request: Request, route_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        r = session.get(BusRoute, route_id)
        if r:
            session.delete(r)
            session.commit()
    return RedirectResponse(url="/admin/bus-routes", status_code=303)


@router.get("/ussd-simulator", response_class=HTMLResponse)
def ussd_simulator():
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Kitochi USSD Simulator (*148*56*127#) — Gophigo</title>
        <style>
            body { font-family: monospace; background: #1e272e; color: white; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; }
            .phone { background: #2f3640; padding: 22px; border-radius: 28px; width: 320px; border: 4px solid #7f8fa6; box-shadow: 0 12px 30px rgba(0,0,0,0.4); }
            .screen { background: #95afc0; color: #130f40; padding: 14px; border-radius: 10px; min-height: 180px; white-space: pre-wrap; font-size: 14px; font-weight: bold; margin-bottom: 12px; }
            input { width: 100%; padding: 10px; border-radius: 6px; border: none; font-size: 15px; box-sizing: border-box; margin-bottom: 10px; }
            .btn-row { display: flex; gap: 8px; }
            button { flex: 1; padding: 10px; border: none; border-radius: 6px; font-weight: bold; cursor: pointer; font-size: 14px; }
        </style>
    </head>
    <body>
        <div class="phone">
            <div style="text-align:center; font-size:12px; color:#dcdde1; margin-bottom:8px;">NOKIA KITOCHI • *148*56*127#</div>
            <input type="text" id="phoneInput" value="0754123456" placeholder="Simu ya Abiria (e.g. 0754123456)">
            <div class="screen" id="ussdScreen">Bonyeza "Piga *148*56*127#" kuanza...</div>
            <input type="text" id="replyInput" placeholder="Andika jibu hapa...">
            <div class="btn-row">
                <button style="background:#e74c3c; color:white;" onclick="resetUssd()">Piga *148*56*127#</button>
                <button style="background:#2ecc71; color:white;" onclick="sendUssd()">Tuma (Send)</button>
            </div>
        </div>
        <script>
            let historySteps = [];
            async function callUssd() {
                const form = new URLSearchParams();
                form.append("sessionId", "sim-12345");
                form.append("serviceCode", "*148*56*127#");
                form.append("phoneNumber", document.getElementById("phoneInput").value);
                form.append("text", historySteps.join("*"));
                const res = await fetch("/ussd", { method: "POST", body: form });
                const txt = await res.text();
                document.getElementById("ussdScreen").innerText = txt.replace(/^(CON|END)\\s*/, "");
            }
            function resetUssd() {
                historySteps = [];
                document.getElementById("replyInput").value = "";
                callUssd();
            }
            function sendUssd() {
                const val = document.getElementById("replyInput").value.trim();
                if (!val) return;
                historySteps.push(val);
                document.getElementById("replyInput").value = "";
                callUssd();
            }
        </script>
    </body>
    </html>
    """
