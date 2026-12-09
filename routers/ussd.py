import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import List
import requests
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from sqlmodel import Session, select

from database import engine
from models import Author, BusRoute, Customer, CustomerWallet, HotelRoom, Product, Purchase, USSDSession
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
            fullname=passenger_name.strip() or f"Mteja {clean_phone[-4:]}",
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


def _get_or_create_system_merchant(session: Session, email: str, name: str, title: str) -> Author:
    merchant = session.exec(select(Author).where(Author.email == email)).first()
    if not merchant:
        merchant = Author(
            fullname=name,
            email=email,
            password=uuid.uuid4().hex,
            phone_number="255700000000",
            book_title=title,
            ebook_price=0.0,
            paperback_price=0.0,
            book_status="Approved",
        )
        session.add(merchant)
        session.commit()
        session.refresh(merchant)
    return merchant


def _get_available_seat(session: Session, route: BusRoute, travel_date_iso: str) -> str | None:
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


def _get_available_room_count(session: Session, room: HotelRoom, check_in_iso: str, nights: int) -> int:
    req_start = datetime.strptime(check_in_iso, "%Y-%m-%d").date()
    req_end = req_start + timedelta(days=nights)
    cutoff_pending = datetime.now(timezone.utc) - timedelta(minutes=15)

    bookings = session.exec(
        select(Purchase).where(
            Purchase.room_id == room.id,
            Purchase.status.in_(["paid", "partially_paid", "pending"]),
        )
    ).all()

    booked_rooms = 0
    for b in bookings:
        if b.status == "pending":
            created = b.created_at
            if created and created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if not created or created < cutoff_pending:
                continue

        if not b.check_in_date:
            continue
        try:
            b_start = datetime.strptime(b.check_in_date, "%Y-%m-%d").date()
            b_end = b_start + timedelta(days=max(1, int(b.nights or 1)))
            if req_start < b_end and req_end > b_start:
                booked_rooms += max(1, int(b.rooms_booked or 1))
        except ValueError:
            continue

    return max(0, int(room.total_rooms or 1) - booked_rooms)


def _parse_departure_utc(date_iso: str, time_str: str | None = "06:00 AM") -> datetime:
    time_part = (time_str or "06:00 AM").strip()
    try:
        local_dt = datetime.strptime(f"{date_iso} {time_part}", "%Y-%m-%d %I:%M %p")
    except ValueError:
        local_dt = datetime.strptime(f"{date_iso} 06:00", "%Y-%m-%d %H:%M")
    return (local_dt - timedelta(hours=3)).replace(tzinfo=timezone.utc)


def _trigger_snippe_ussd_push_sync(
    phone: str, passenger_name: str, email: str, amount: float, description: str, purchase_ref: str
):
    api_key = os.environ.get("SNIPPE_API_KEY")
    if not api_key:
        return False, "SNIPPE_API_KEY missing"

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    parts = (passenger_name or "Mteja Gophigo").strip().split(" ", 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else "Gophigo"
    clean_phone = _normalize_tz_phone(phone)

    payload = {
        "phone_number": clean_phone,
        "webhook_url": "https://www.gophigo.co.tz/snippe-webhook",
        "customer": {"firstname": first_name, "lastname": last_name, "email": email},
        "business_name": "Gophigo",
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


async def _process_stay_flow(
    clean_phone: str, category: str, sub_steps: list[str]
) -> tuple[bool, str]:
    """Mtiririko wa pamoja wa Hotel (category='Hotel') na Apartment (category='Apartment')."""
    label_sw = "Hotel / Lodge" if category == "Hotel" else "Apartment"
    region_map = {
        "1": ("DAR", "Dar es Salaam"),
        "2": ("MWZ", "Mwanza"),
        "3": ("ARU", "Arusha"),
        "4": ("ZNZ", "Zanzibar"),
        "5": ("KIG", "Kigoma"),
    }

    if len(sub_steps) == 0:
        return True, (
            f"Chagua Mkoa ({label_sw}):\n"
            "1. Dar / Kigamboni\n"
            "2. Mwanza\n"
            "3. Arusha\n"
            "4. Zanzibar\n"
            "5. Kigoma"
        )

    reg_choice = sub_steps[0]
    if reg_choice not in region_map:
        return False, "Chaguo la mkoa si sahihi. Anza upya."
    reg_code, reg_name = region_map[reg_choice]

    if len(sub_steps) == 1:
        today_str = datetime.now().strftime("%d/%m")
        tomorrow_str = (datetime.now() + timedelta(days=1)).strftime("%d/%m")
        return True, (
            f"{label_sw} - {reg_name}\n"
            "Tarehe ya kuingia (Check-in):\n"
            f"1. Leo ({today_str})\n"
            f"2. Kesho ({tomorrow_str})\n"
            "Au andika tarehe (DD/MM/YYYY)"
        )

    date_choice = sub_steps[1]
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
        return False, "Tarehe ya kuingia imeshapita."

    check_in_iso = dt_obj.strftime("%Y-%m-%d")
    check_in_display = dt_obj.strftime("%d/%m/%Y")

    if len(sub_steps) == 2:
        return True, "Utakaa usiku (nights) mingapi?\n(Mfano: 1, 2, 3)"

    nights_str = sub_steps[2]
    if not nights_str.isdigit() or not (1 <= int(nights_str) <= 60):
        return False, "Idadi ya usiku si sahihi (weka namba kati ya 1 na 60)."
    nights = int(nights_str)
    check_out_iso = (dt_obj.date() + timedelta(days=nights)).strftime("%Y-%m-%d")

    with Session(engine) as session:
        properties = session.exec(
            select(Product).where(
                Product.category == category,
                Product.status == "Approved",
                Product.is_hidden == False,
                Product.region_code == reg_code,
            )
        ).all()

        available_options: list[tuple[Product, HotelRoom]] = []
        for prop in properties:
            rooms = session.exec(
                select(HotelRoom).where(HotelRoom.product_id == prop.id, HotelRoom.is_active == True)
            ).all()
            for rm in rooms:
                if _get_available_room_count(session, rm, check_in_iso, nights) > 0:
                    available_options.append((prop, rm))

        available_options = available_options[:5]

        if len(sub_steps) == 3:
            if not available_options:
                return False, f"Samahani, hakuna {label_sw} yenye nafasi {reg_name} tarehe {check_in_display}."
            lines = [f"Chagua {label_sw} ({nights} usiku):"]
            for idx, (prop, rm) in enumerate(available_options, start=1):
                short_title = prop.ussd_short_name or prop.title[:13]
                lines.append(f"{idx}. {short_title} ({rm.room_type}) - {rm.rate_per_night:,.0f}/usiku")
            return True, "\n".join(lines)

        opt_str = sub_steps[3]
        if not opt_str.isdigit() or not (1 <= int(opt_str) <= len(available_options)):
            return False, "Chaguo si sahihi. Anza upya."

        selected_prop, selected_room = available_options[int(opt_str) - 1]
        total_stay_cost = round(float(selected_room.rate_per_night) * nights, 2)

        if len(sub_steps) == 4:
            return True, (
                f"{selected_prop.title} ({selected_room.room_type})\n"
                f"Jumla ({nights} usiku): TZS {total_stay_cost:,.0f}\n"
                "Andika jina kamili la mgeni:"
            )

        guest_name = sub_steps[4].strip().title()
        if len(guest_name) < 3:
            return False, "Jina ni fupi mno. Tafadhali anza upya."

        checkin_utc = _parse_departure_utc(check_in_iso, "02:00 PM")
        can_lipapolepole = (checkin_utc - datetime.now(timezone.utc)) > timedelta(hours=72)

        if len(sub_steps) == 5:
            if can_lipapolepole:
                deposit = total_stay_cost * 0.50
                return True, (
                    f"{selected_prop.title} | TZS {total_stay_cost:,.0f}\n"
                    "Chagua malipo:\n"
                    f"1. Lipa Yote ({total_stay_cost:,.0f})\n"
                    f"2. LipaPolepole (Kianzio {deposit:,.0f})"
                )
            return True, (
                f"{selected_prop.title} | TZS {total_stay_cost:,.0f}\n"
                "1. Lipa Yote\n"
                "(Kuingia chini ya saa 72 ni malipo kamili)"
            )

        pay_choice = sub_steps[5]
        is_lp = (pay_choice == "2") and can_lipapolepole
        if pay_choice not in ("1", "2") or (pay_choice == "2" and not can_lipapolepole):
            return False, "Chaguo la malipo si sahihi. Anza upya."

        if _get_available_room_count(session, selected_room, check_in_iso, nights) <= 0:
            return False, f"Samahani, chumba cha mwisho cha {selected_prop.title} kimechukuliwa sasa hivi."

        amount_to_charge = round(total_stay_cost * 0.50, 2) if is_lp else total_stay_cost
        customer = _get_or_create_ussd_customer(session, clean_phone, guest_name)
        merchant = _get_or_create_system_merchant(
            session, "stays@gophigo.co.tz", "Gophigo Stays & Hospitality", "Partner Hotels & Apartments"
        )

        purchase_ref = f"GPH-{uuid.uuid4().hex[:6].upper()}"
        stay_title = f"{selected_prop.title} - {selected_room.room_type} ({check_in_display}, {nights} usiku)"

        purchase = Purchase(
            customer_id=customer.id,
            author_id=selected_prop.author_id or merchant.id,
            book_title=stay_title,
            format_bought=category,
            phone_number=clean_phone,
            reference=purchase_ref,
            amount_paid=0.0,
            supporter_tier="Standard",
            status="pending",
            room_id=selected_room.id,
            check_in_date=check_in_iso,
            check_out_date=check_out_iso,
            nights=nights,
            rooms_booked=1,
            passenger_name=guest_name,
            departure_datetime=checkin_utc,
            is_installment=is_lp,
            total_price=total_stay_cost,
            balance_due=total_stay_cost,
            installment_deadline=(checkin_utc - timedelta(hours=48)) if is_lp else None,
        )
        session.add(purchase)
        session.commit()

        ok, info = await _trigger_snippe_ussd_push(
            phone=clean_phone,
            passenger_name=guest_name,
            email=customer.email,
            amount=amount_to_charge,
            description=f"{category} #{purchase_ref}: {selected_prop.title}",
            purchase_ref=purchase_ref,
        )

        if ok:
            if info:
                purchase.snippe_ref = info
                session.add(purchase)
                session.commit()

            if is_lp:
                return False, (
                    f"Oda #{purchase_ref} ({selected_prop.title}) imewekwa!\n"
                    f"Weka PIN kulipa kianzio TZS {amount_to_charge:,.0f}.\n"
                    "Malizia salio saa 48 kabla ya kuingia au utakatwa 50%."
                )

            return False, (
                f"Asante {guest_name}!\n"
