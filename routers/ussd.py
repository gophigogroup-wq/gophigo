import os
import uuid
from datetime import datetime, timedelta
import requests
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, BusRoute, Customer, Purchase
from security import get_signed_cookie

router = APIRouter()

# In-memory session store for Beem Africa step-by-step USSD sessions
BEEM_SESSIONS: dict[str, list[str]] = {}


def _normalize_tz_phone(phone: str) -> str:
    clean = (phone or "").strip().replace(" ", "").replace("+", "")
    if clean.startswith("0") and len(clean) == 10:
        return "255" + clean[1:]
    return clean


def _get_or_create_ussd_customer(session: Session, phone: str, passenger_name: str) -> Customer:
    clean_phone = _normalize_tz_phone(phone)
    pseudo_email = f"{clean_phone}@ussd.gophigo.co.tz"
    customer = session.exec(select(Customer).where(Customer.email == pseudo_email)).first()
    if not customer:
        customer = Customer(
            fullname=passenger_name.strip() or f"Abiria {clean_phone[-4:]}",
            email=pseudo_email,
            password_hash="USSD_NO_PASSWORD",
            phone=clean_phone,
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
            password_hash="SYSTEM_BUS_ACCOUNT",
            phone="255700000000",
            book_title="Regional Bus Tickets",
            ebook_price=0.0,
            paperback_price=0.0,
            book_status="Approved",
        )
        session.add(merchant)
        session.commit()
        session.refresh(merchant)
    return merchant


def _trigger_snippe_ussd_push(phone: str, passenger_name: str, email: str, amount: float, description: str, purchase_ref: str):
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
        if res.status_code in [200, 201]:
            data = res.json()
            snippe_ref = data.get("data", {}).get("reference", "")
            return True, snippe_ref
        return False, res.text
    except Exception as e:
        return False, str(e)


def _process_ussd_steps(phone_number: str, raw_steps: list[str]) -> tuple[bool, str]:
    """Returns (is_continue, message_text)."""
    if len(raw_steps) == 0:
        return True, (
            "Karibu Gophigo Tiketi\n"
            "Unataka kusafiri kutoka wapi?\n"
            "(Mfano: Kigoma, Dar, Mwanza)"
        )

    origin_input = raw_steps[0]

    if len(raw_steps) == 1:
        if not origin_input:
            return True, "Tafadhali andika mji unaotoka:\n(Mfano: Kigoma)"
        return True, (
            f"Kutoka: {origin_input.title()}\n"
            "Unakwenda wapi?\n"
            "(Mfano: Dar, Dodoma, Arusha)"
        )

    dest_input = raw_steps[1]

    if len(raw_steps) == 2:
        if not dest_input:
            return True, "Tafadhali andika mji unaokwenda:"
        today_str = datetime.now().strftime("%d/%m")
        tomorrow_str = (datetime.now() + timedelta(days=1)).strftime("%d/%m")
        return True, (
            f"{origin_input.title()} -> {dest_input.title()}\n"
            "Chagua tarehe ya safari:\n"
            f"1. Leo ({today_str})\n"
            f"2. Kesho ({tomorrow_str})"
        )

    date_choice = raw_steps[2]
    if date_choice == "1":
        travel_date = datetime.now().strftime("%d/%m/%Y")
    elif date_choice == "2":
        travel_date = (datetime.now() + timedelta(days=1)).strftime("%d/%m/%Y")
    else:
        travel_date = date_choice

    with Session(engine) as session:
        all_routes = session.exec(select(BusRoute).where(BusRoute.is_active == True)).all()
        matched_buses = [
            r for r in all_routes
            if origin_input.lower() in r.origin.lower() and dest_input.lower() in r.destination.lower()
        ][:5]

        if len(raw_steps) == 3:
            if not matched_buses:
                return False, (
                    f"Samahani, hakuna basi la {origin_input.title()} kwenda {dest_input.title()} kwa sasa.\n"
                    "Piga tena kujaribu njia nyingine."
                )
            lines = [f"Chagua Basi ({travel_date}):"]
            for idx, bus in enumerate(matched_buses, start=1):
                lines.append(f"{idx}. Lipa {bus.fare:,.0f} kwa {bus.bus_company}")
            return True, "\n".join(lines)

        bus_choice_str = raw_steps[3]
        if not bus_choice_str.isdigit() or not (1 <= int(bus_choice_str) <= len(matched_buses)):
            return False, "Chaguo si sahihi. Tafadhali anza upya."

        selected_bus = matched_buses[int(bus_choice_str) - 1]

        if len(raw_steps) == 4:
            return True, (
                f"{selected_bus.bus_company}\n"
                f"Nauli: TZS {selected_bus.fare:,.0f} ({travel_date})\n"
                "Andika jina kamili la abiria:"
            )

        passenger_name = raw_steps[4].title()
        customer = _get_or_create_ussd_customer(session, phone_number, passenger_name)
        merchant = _get_or_create_bus_merchant(session)

        purchase_ref = str(uuid.uuid4())
        ticket_title = f"{selected_bus.bus_company} ({selected_bus.origin} - {selected_bus.destination} | {travel_date})"

        purchase = Purchase(
            customer_id=customer.id,
            author_id=merchant.id,
            book_title=ticket_title,
            format_bought="Ticket",
            phone_number=_normalize_tz_phone(phone_number),
            reference=purchase_ref,
            amount_paid=float(selected_bus.fare),
            supporter_tier="Standard",
            status="pending",
        )
        session.add(purchase)
        session.commit()

        ok, info = _trigger_snippe_ussd_push(
            phone=phone_number,
            passenger_name=passenger_name,
            email=customer.email,
            amount=float(selected_bus.fare),
            description=f"Tiketi: {selected_bus.bus_company} {selected_bus.origin}-{selected_bus.destination}",
            purchase_ref=purchase_ref,
        )

        if ok:
            if info:
                purchase.snippe_ref = info
                session.add(purchase)
                session.commit()
            return False, (
                f"Asante {passenger_name}!\n"
                f"Ombi la malipo TZS {selected_bus.fare:,.0f} ({selected_bus.bus_company}) limetumwa kwenye simu yako.\n"
                "Weka PIN yako kupata tiketi kwa SMS."
            )
        else:
            purchase.status = "failed"
            session.add(purchase)
            session.commit()
            return False, (
                "Samahani, mtandao wa malipo una changamoto kwa sasa.\n"
                "Tafadhali jaribu tena baada ya dakika chache."
            )


@router.post("/ussd")
async def ussd_callback(request: Request):
    content_type = (request.headers.get("content-type") or "").lower()

    # 1. Beem Africa JSON USSD Gateway Format
    if "application/json" in content_type:
        body = await request.json()
        command = str(body.get("command") or "initiate").lower()
        msisdn = str(body.get("msisdn") or "")
        session_id = str(body.get("session_id") or msisdn)
        operator = str(body.get("operator") or "")
        payload = body.get("payload") or {}
        user_reply = str(payload.get("response") or "").strip()

        if command == "initiate" or session_id not in BEEM_SESSIONS:
            BEEM_SESSIONS[session_id] = []
        elif user_reply:
            BEEM_SESSIONS[session_id].append(user_reply)

        steps = BEEM_SESSIONS[session_id]
        is_continue, message_text = _process_ussd_steps(msisdn, steps)

        if not is_continue:
            BEEM_SESSIONS.pop(session_id, None)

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
    is_continue, message_text = _process_ussd_steps(phone_number, raw_steps)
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
        <div style="max-width:820px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <h2 style="margin:0; color:#2c3e50;">🚌 Partner Bus Routes (*150*50# USSD)</h2>
                    <a href="/ussd-simulator" style="background:#1e272e; color:#f1c40f; padding:8px 14px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13px;">📱 Open Kitochi Simulator</a>
                </div>
                <form action="/admin/bus-routes/add" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(160px, 1fr)); gap:10px; margin-top:16px;">
                    <input type="text" name="bus_company" placeholder="Bus Name (e.g. Abood Bus Service)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="origin" placeholder="From (e.g. Kigoma)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="destination" placeholder="To (e.g. Dar es Salaam)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="fare" placeholder="Fare TZS (e.g. 50000)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="departure_time" placeholder="Time (e.g. 06:00 AM)" value="06:00 AM" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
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
                            <th style="padding:10px;">Action</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="5" style="padding:20px; text-align:center; color:#7f8c8d;">No bus routes added yet.</td></tr>'}</tbody>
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
):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        session.add(
            BusRoute(
                bus_company=bus_company.strip(),
                origin=origin.strip().title(),
                destination=destination.strip().title(),
                fare=fare,
                departure_time=departure_time.strip(),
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
        <title>Kitochi USSD Simulator (*150*50#) — Gophigo</title>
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
            <div style="text-align:center; font-size:12px; color:#dcdde1; margin-bottom:8px;">NOKIA KITOCHI • *150*50#</div>
            <input type="text" id="phoneInput" value="0754123456" placeholder="Simu ya Abiria (e.g. 0754123456)">
            <div class="screen" id="ussdScreen">Bonyeza "Piga *150*50#" kuanza...</div>
            <input type="text" id="replyInput" placeholder="Andika jibu hapa...">
            <div class="btn-row">
                <button style="background:#e74c3c; color:white;" onclick="resetUssd()">Piga *150*50#</button>
                <button style="background:#2ecc71; color:white;" onclick="sendUssd()">Tuma (Send)</button>
            </div>
        </div>
        <script>
            let historySteps = [];
            async function callUssd() {
                const form = new URLSearchParams();
                form.append("sessionId", "sim-12345");
                form.append("serviceCode", "*150*50#");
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
