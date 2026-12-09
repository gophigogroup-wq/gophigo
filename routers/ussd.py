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
                f"Ombi la TZS {amount_to_charge:,.0f} ({selected_prop.title}) limetumwa.\n"
                "Weka PIN yako kupata vocha ya kuingia kwa SMS."
            )
        else:
            purchase.status = "failed"
            session.add(purchase)
            session.commit()
            return False, "Samahani, mtandao wa malipo una changamoto. Jaribu tena."


async def _process_ussd_steps(phone_number: str, raw_steps: list[str]) -> tuple[bool, str]:
    """Menyu Kuu ya GOPHIGO (*148*56*127#)."""
    clean_phone = _normalize_tz_phone(phone_number)

    if len(raw_steps) == 0:
        return True, (
            "Karibu GOPHIGO (*148*56*127#)\n"
            "1. LipaPolepole (Lipa Awamu)\n"
            "2. Kata Tiketi ya Basi\n"
            "3. Hotel, Apartment & Mgahawa\n"
            "4. Kumbi (Harusi & Mikutano)\n"
            "5. Salio & Oda Zangu"
        )

    main_choice = raw_steps[0]

    # --- OPTION 5: WALLET & BOOKINGS ---
    if main_choice == "5":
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
                extra = f" Siti {latest.seat_number}" if latest.seat_number else ""
                info_txt = f"Oda: #{latest.reference}{extra} ({latest.status})"
            else:
                info_txt = "Hakuna oda bado."
            return False, f"GOPHIGO Wallet: TZS {bal:,}\n{info_txt}"

    # --- OPTION 1: LIPAPOLEPOLE TOP-UP ---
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
                    "Piga *148*56*127# kuanza oda mpya."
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
                passenger_name=booking.passenger_name or (customer.fullname if customer else "Mteja"),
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

    # --- OPTION 3: HOTEL, APARTMENT & RESTAURANT SUB-MENU ---
    if main_choice == "3":
        if len(raw_steps) == 1:
            return True, (
                "Chagua Huduma:\n"
                "1. Hotel / Lodge\n"
                "2. Apartment\n"
                "3. Restaurant & Food Delivery"
            )
        sub_choice = raw_steps[1]
        if sub_choice == "1":
            return await _process_stay_flow(clean_phone, "Hotel", raw_steps[2:])
        elif sub_choice == "2":
            return await _process_stay_flow(clean_phone, "Apartment", raw_steps[2:])
        elif sub_choice == "3":
            return False, (
                "Huduma ya Restaurant & Food Delivery (Take-away) inafunguliwa hivi karibuni.\n"
                "Tembelea www.gophigo.co.tz"
            )
        return False, "Chaguo si sahihi. Piga *148*56*127# tena."

    # --- OPTION 4: KUMBI ZA MAHARUSI NA MIKUTANO ---
    if main_choice == "4":
        return False, (
            "Huduma ya Kumbi za Maharusi na Mikutano (ikiwemo Gophigo Kingdom) inafunguliwa hivi karibuni.\n"
            "Tembelea www.gophigo.co.tz"
        )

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

            final_seat = _get_available_seat(session, selected_bus, travel_date_iso)
            if not final_seat:
                return False, f"Samahani, siti ya mwisho ya {selected_bus.bus_company} imechukuliwa sasa hivi."

            amount_to_charge = round(float(selected_bus.fare) * 0.50, 2) if is_lp else float(selected_bus.fare)
            customer = _get_or_create_ussd_customer(session, clean_phone, passenger_name)
            merchant = _get_or_create_system_merchant(
                session, "buses@gophigo.co.tz", "Gophigo Bus Ticketing", "Regional Bus Tickets"
            )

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

    form = await request.form()
    phone_number = str(form.get("phoneNumber") or "")
    text = str(form.get("text") or "")
    raw_steps = [s.strip() for s in text.split("*")] if text != "" else []
    is_continue, message_text = await _process_ussd_steps(phone_number, raw_steps)
    prefix = "CON " if is_continue else "END "
    return PlainTextResponse(prefix + message_text)


# --- ADMIN: MANAGE HOTELS & APARTMENTS SEPARATELY (MIN 3 PHOTOS) ---
@router.get("/admin/stays", response_class=HTMLResponse)
def manage_stays(request: Request):
    from fastpai import get_navbar, FOOTER
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        stays = session.exec(
            select(Product).where(Product.category.in_(["Hotel", "Apartment"]))
        ).all()
        rows = ""
        for p in stays:
            rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == p.id)).all()
            room_summary = ", ".join(
                [f"{r.room_type} ({r.total_rooms} vyumba @ TZS {r.rate_per_night:,.0f})" for r in rooms]
            ) or "Hakuna chumba bado"
            pics = json.loads(p.gallery_images or "[]")
            badge_bg = "#2980b9" if p.category == "Hotel" else "#8e44ad"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="background:{badge_bg}; color:white; padding:3px 8px; border-radius:4px; font-size:11px;">{p.category}</span>
                    <strong style="margin-left:6px;">{p.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d; margin-top:3px;">📸 Picha {len(pics)}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{p.region or p.region_code} ({p.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{room_summary}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <form action="/admin/stays/delete/{p.id}" method="POST" style="margin:0;">
                        <button type="submit" style="background:#e74c3c; color:white; border:none; padding:5px 10px; border-radius:4px; cursor:pointer;">Delete</button>
                    </form>
                </td>
            </tr>
            """

    return f"""
    <html>
    <head><title>Manage Hotels & Apartments — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:960px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <h2 style="margin:0; color:#2c3e50;">🏨 Register Hotel or Apartment (*148*56*127#)</h2>
                    <a href="/ussd-simulator" style="background:#1e272e; color:#f1c40f; padding:8px 14px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13px;">📱 Open Kitochi Simulator</a>
                </div>
                <form action="/admin/stays/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:10px; margin-top:16px;">
                    <select name="category" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="Hotel">Hotel / Lodge</option>
                        <option value="Apartment">Apartment</option>
                    </select>
                    <input type="text" name="title" placeholder="Name (e.g. Gophigo Kingdom)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="region_code" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="DAR">Dar es Salaam / Kigamboni</option>
                        <option value="MWZ">Mwanza</option>
                        <option value="ARU">Arusha</option>
                        <option value="ZNZ">Zanzibar</option>
                        <option value="KIG">Kigoma</option>
                    </select>
                    <input type="text" name="district" placeholder="Area (e.g. Kigamboni)" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="room_type" placeholder="Room (e.g. Suite / 2-Bedroom)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="rate_per_night" placeholder="Rate/Night TZS (e.g. 80000)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="total_rooms" placeholder="GOPHIGO Rooms (e.g. 4)" value="4" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <div style="grid-column: 1 / -1;">
                        <label style="font-size:13px; font-weight:bold; color:#2c3e50; display:block; margin-bottom:4px;">
                            📸 Pakia Picha za Mandhari (Zisipungue 3 — Nje, Chumba, Bafu/Sebule):
                        </label>
                        <input type="file" name="photos" accept="image/*" multiple required style="padding:8px; border:1px dashed #3498db; border-radius:6px; width:100%; background:#f8fbff;">
                    </div>
                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:12px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1;">+ Save Hotel / Apartment</button>
                </form>
            </div>
            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Type & Property Name</th>
                            <th style="padding:10px;">Location</th>
                            <th style="padding:10px;">Room & Rate</th>
                            <th style="padding:10px;">Action</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center; color:#7f8c8d;">No Hotels or Apartments registered yet.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@router.post("/admin/stays/add")
async def add_stay_property(
    request: Request,
    category: str = Form(...),
    title: str = Form(...),
    region_code: str = Form(...),
    district: str = Form(""),
    room_type: str = Form(...),
    rate_per_night: float = Form(...),
    total_rooms: int = Form(4),
    photos: List[UploadFile] = File(...),
):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    valid_photos = [p for p in photos if p.filename]
    if len(valid_photos) < 3:
        return HTMLResponse(
            "<script>alert('Tafadhali pakia picha zisizopungua 3 (Nje, Chumba, na Mandhari) kabla ya kusajili!'); window.history.back();</script>",
            status_code=400,
        )

    import boto3
    r2_endpoint = os.environ.get("R2_ENDPOINT_URL") or os.environ.get("CLOUDFLARE_R2_ENDPOINT")
    r2_key = os.environ.get("R2_ACCESS_KEY_ID") or os.environ.get("AWS_ACCESS_KEY_ID")
    r2_secret = os.environ.get("R2_SECRET_ACCESS_KEY") or os.environ.get("AWS_SECRET_ACCESS_KEY")
    r2_bucket = os.environ.get("R2_BUCKET_NAME", "gophigo")
    r2_public = (os.environ.get("R2_PUBLIC_URL") or "").rstrip("/")

    uploaded_urls: list[str] = []
    if r2_endpoint and r2_key and r2_secret:
        s3 = boto3.client(
            "s3",
            endpoint_url=r2_endpoint,
            aws_access_key_id=r2_key,
            aws_secret_access_key=r2_secret,
            region_name="auto",
        )
        for photo in valid_photos[:8]:
            ext = os.path.splitext(photo.filename or "")[1].lower() or ".jpg"
            key = f"stays/{uuid.uuid4().hex}{ext}"
            content = await photo.read()
            s3.put_object(
                Bucket=r2_bucket,
                Key=key,
                Body=content,
                ContentType=photo.content_type or "image/jpeg",
            )
            public_url = f"{r2_public}/{key}" if r2_public else f"{r2_endpoint.rstrip('/')}/{r2_bucket}/{key}"
            uploaded_urls.append(public_url)
    else:
        os.makedirs("static/uploads/stays", exist_ok=True)
        for photo in valid_photos[:8]:
            ext = os.path.splitext(photo.filename or "")[1].lower() or ".jpg"
            fname = f"{uuid.uuid4().hex}{ext}"
            fpath = os.path.join("static/uploads/stays", fname)
            content = await photo.read()
            with open(fpath, "wb") as f:
                f.write(content)
            uploaded_urls.append(f"/static/uploads/stays/{fname}")

    region_names = {"DAR": "Dar es Salaam", "MWZ": "Mwanza", "ARU": "Arusha", "ZNZ": "Zanzibar", "KIG": "Kigoma"}
    clean_cat = "Apartment" if category == "Apartment" else "Hotel"

    with Session(engine) as session:
        merchant = _get_or_create_system_merchant(
            session, "stays@gophigo.co.tz", "Gophigo Stays & Hospitality", "Partner Hotels & Apartments"
        )
        prop = Product(
            author_id=merchant.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category=clean_cat,
            price=rate_per_night,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region_names.get(region_code, region_code),
            region_code=region_code,
            district=district.strip().title(),
            product_code=f"STAY-{uuid.uuid4().hex[:6].upper()}",
            status="Approved",
        )
        session.add(prop)
        session.commit()
        session.refresh(prop)

        room = HotelRoom(
            product_id=prop.id,
            room_type=room_type.strip(),
            rate_per_night=rate_per_night,
            total_rooms=max(1, total_rooms),
            available_rooms=max(1, total_rooms),
        )
        session.add(room)
        session.commit()

    return RedirectResponse(url="/admin/stays", status_code=303)


@router.post("/admin/stays/delete/{product_id}")
def delete_stay_property(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == product_id)).all()
        for rm in rooms:
            session.delete(rm)
        prop = session.get(Product, product_id)
        if prop:
            session.delete(prop)
        session.commit()
    return RedirectResponse(url="/admin/stays", status_code=303)


# --- ADMIN: MANAGE BUS ROUTES ---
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
            <input type="text" id="phoneInput" value="0754123456" placeholder="Simu ya Mteja (e.g. 0754123456)">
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

# --- PARTNER / AUTHOR DASHBOARD: REGISTER HOTEL OR APARTMENT (MIN 3 PHOTOS) ---

@router.get("/author/stays", response_class=HTMLResponse)
def author_manage_stays(request: Request):
    from fastpai import get_navbar, FOOTER
    author_id_str = get_signed_cookie(request, "author_session")
    if not author_id_str:
        return RedirectResponse(url="/author-login", status_code=303)

    author_id = int(author_id_str)
    with Session(engine) as session:
        stays = session.exec(
            select(Product).where(
                Product.author_id == author_id,
                Product.category.in_(["Hotel", "Apartment"]),
            )
        ).all()

        rows = ""
        for p in stays:
            rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == p.id)).all()
            room_summary = ", ".join(
                [f"{r.room_type} ({r.total_rooms} vyumba @ TZS {r.rate_per_night:,.0f})" for r in rooms]
            ) or "Hakuna chumba bado"
            pics = json.loads(p.gallery_images or "[]")
            badge_bg = "#2980b9" if p.category == "Hotel" else "#8e44ad"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="background:{badge_bg}; color:white; padding:3px 8px; border-radius:4px; font-size:11px;">{p.category}</span>
                    <strong style="margin-left:6px;">{p.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d; margin-top:3px;">📸 Picha {len(pics)}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{p.region or p.region_code} ({p.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{room_summary}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="color:#27ae60; font-weight:bold;">{p.status}</span>
                </td>
            </tr>
            """

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Sajili Hotel au Apartment Yako — Gophigo</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:960px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <h2 style="margin:0 0 6px; color:#2c3e50;">🏨 Sajili Hotel au Apartment Yako</h2>
                <p style="color:#7f8c8d; font-size:13px; margin-top:0;">Weka picha zisizopungua 3 (Nje, Chumba cha kulala, na Bafu/Sebule) kuvutia wateja.</p>
                <form action="/author/stays/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:10px; margin-top:16px;">
                    <select name="category" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="Hotel">Hotel / Lodge</option>
                        <option value="Apartment">Apartment</option>
                    </select>
                    <input type="text" name="title" placeholder="Jina (mfano: Gophigo Kingdom)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="region_code" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="DAR">Dar es Salaam / Kigamboni</option>
                        <option value="MWZ">Mwanza</option>
                        <option value="ARU">Arusha</option>
                        <option value="ZNZ">Zanzibar</option>
                        <option value="KIG">Kigoma</option>
                    </select>
                    <input type="text" name="district" placeholder="Eneo / Wilaya (mfano: Kigamboni)" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="room_type" placeholder="Aina ya Chumba (mfano: 2-Bedroom / Suite)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="rate_per_night" placeholder="Bei kwa Usiku TZS (mfano: 80000)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="total_rooms" placeholder="Vyumba vya GOPHIGO (mfano: 4)" value="4" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <div style="grid-column: 1 / -1;">
                        <label style="font-size:13px; font-weight:bold; color:#2c3e50; display:block; margin-bottom:4px;">
                            📸 Chagua Picha Zisizopungua 3 (Bonyeza Ctrl/Select kuchagua nyingi kwa pamoja):
                        </label>
                        <input type="file" name="photos" accept="image/*" multiple required style="padding:10px; border:1px dashed #3498db; border-radius:6px; width:100%; background:#f8fbff;">
                    </div>
                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:12px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1;">
                        Hifadhi Hotel / Apartment Yangu
                    </button>
                </form>
            </div>
            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Aina & Jina</th>
                            <th style="padding:10px;">Mahali</th>
                            <th style="padding:10px;">Chumba & Bei</th>
                            <th style="padding:10px;">Hali</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center; color:#7f8c8d;">Bado hujasajili Hotel wala Apartment.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@router.post("/author/stays/add")
async def author_add_stay_property(
    request: Request,
    category: str = Form(...),
    title: str = Form(...),
    region_code: str = Form(...),
    district: str = Form(""),
    room_type: str = Form(...),
    rate_per_night: float = Form(...),
    total_rooms: int = Form(4),
    photos: List[UploadFile] = File(...),
):
    author_id_str = get_signed_cookie(request, "author_session")
    if not author_id_str:
        return RedirectResponse(url="/author-login", status_code=303)

    valid_photos = [p for p in photos if p.filename]
    if len(valid_photos) < 3:
        return HTMLResponse(
            "<script>alert('Tafadhali pakia picha zisizopungua 3 (Nje, Chumba, na Mandhari)!'); window.history.back();</script>",
            status_code=400,
        )

    import boto3
    r2_endpoint = os.environ.get("R2_ENDPOINT_URL") or os.environ.get("CLOUDFLARE_R2_ENDPOINT")
    r2_key = os.environ.get("R2_ACCESS_KEY_ID") or os.environ.get("AWS_ACCESS_KEY_ID")
    r2_secret = os.environ.get("R2_SECRET_ACCESS_KEY") or os.environ.get("AWS_SECRET_ACCESS_KEY")
    r2_bucket = os.environ.get("R2_BUCKET_NAME", "gophigo")
    r2_public = (os.environ.get("R2_PUBLIC_URL") or "").rstrip("/")

    uploaded_urls: list[str] = []
    if r2_endpoint and r2_key and r2_secret:
        s3 = boto3.client(
            "s3",
            endpoint_url=r2_endpoint,
            aws_access_key_id=r2_key,
            aws_secret_access_key=r2_secret,
            region_name="auto",
        )
        for photo in valid_photos[:8]:
            ext = os.path.splitext(photo.filename or "")[1].lower() or ".jpg"
            key = f"stays/{uuid.uuid4().hex}{ext}"
            content = await photo.read()
            s3.put_object(
                Bucket=r2_bucket,
                Key=key,
                Body=content,
                ContentType=photo.content_type or "image/jpeg",
            )
            public_url = f"{r2_public}/{key}" if r2_public else f"{r2_endpoint.rstrip('/')}/{r2_bucket}/{key}"
            uploaded_urls.append(public_url)
    else:
        os.makedirs("static/uploads/stays", exist_ok=True)
        for photo in valid_photos[:8]:
            ext = os.path.splitext(photo.filename or "")[1].lower() or ".jpg"
            fname = f"{uuid.uuid4().hex}{ext}"
            fpath = os.path.join("static/uploads/stays", fname)
            content = await photo.read()
            with open(fpath, "wb") as f:
                f.write(content)
            uploaded_urls.append(f"/static/uploads/stays/{fname}")

    region_names = {"DAR": "Dar es Salaam", "MWZ": "Mwanza", "ARU": "Arusha", "ZNZ": "Zanzibar", "KIG": "Kigoma"}
    clean_cat = "Apartment" if category == "Apartment" else "Hotel"

    with Session(engine) as session:
        prop = Product(
            author_id=int(author_id_str),
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category=clean_cat,
            price=rate_per_night,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region_names.get(region_code, region_code),
            region_code=region_code,
            district=district.strip().title(),
            product_code=f"STAY-{uuid.uuid4().hex[:6].upper()}",
            status="Approved",
        )
        session.add(prop)
        session.commit()
        session.refresh(prop)

        room = HotelRoom(
            product_id=prop.id,
            room_type=room_type.strip(),
            rate_per_night=rate_per_night,
            total_rooms=max(1, total_rooms),
            available_rooms=max(1, total_rooms),
        )
        session.add(room)
        session.commit()

    return RedirectResponse(url="/author/stays", status_code=303)
