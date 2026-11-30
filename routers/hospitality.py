import json
import os
import uuid
from datetime import date
import cloudinary.uploader
import requests
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from database import engine
from models import Author, Customer, HotelRoom, Product, Purchase
from security import get_signed_cookie

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _shared_ui():
    from fastpai import get_navbar, FOOTER, TZ_REGIONS_DISTRICTS
    return get_navbar, FOOTER, TZ_REGIONS_DISTRICTS


def _normalize_tz_phone(phone: str) -> str:
    clean = phone.strip().replace(" ", "").replace("+", "")
    if clean.startswith("0") and len(clean) == 10:
        return "255" + clean[1:]
    return clean


def _booking_waiting_html(
    navbar: str,
    footer: str,
    amount: float,
    phone: str,
    check_in_date: str,
    nights: int,
    rooms_booked: int,
    purchase_ref: str,
) -> str:
    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Confirm Room Booking — Gophigo</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
        {navbar}
        <div style="padding:45px 15px;">
            <div style="background:white; max-width:450px; margin:auto; padding:30px 24px; border-radius:12px; text-align:center; box-shadow:0 4px 16px rgba(0,0,0,0.08);">
                <div style="font-size:44px; margin-bottom:10px;">🏨</div>
                <h2 style="color:#2ecc71; margin:0 0 10px;">Booking Prompt Sent!</h2>
                <p style="color:#2c3e50; font-size:15px;">
                    Approve the <strong>{amount:,.0f} TZS</strong> mobile money request sent to <strong>{phone}</strong>.
                </p>
                <p style="color:#555; font-size:13.5px;">
                    Check-In: <strong>{check_in_date}</strong> ({nights} night(s), {rooms_booked} room(s))
                </p>
                <div id="statusBanner" style="background:#fff8e1; color:#7f6000; padding:10px; border-radius:6px; font-size:13px; font-weight:bold; margin:16px 0;">
                    ⏳ Waiting for mobile money confirmation...
                </div>
                <p style="color:#95a5a6; font-size:12px;">Ref: {purchase_ref}</p>
                <a href="/my-library" style="display:inline-block; margin-top:10px; background:#3498db; color:white; padding:12px 24px; text-decoration:none; border-radius:6px; font-weight:bold;">
                    View Voucher in My Library
                </a>
            </div>
        </div>
        <script>
            const ref = "{purchase_ref}";
            const timer = setInterval(async () => {{
                try {{
                    const res = await fetch("/api/payment-status/" + ref);
                    const data = await res.json();
                    if (data.status === "paid") {{
                        clearInterval(timer);
                        const banner = document.getElementById("statusBanner");
                        banner.style.background = "#d4edda";
                        banner.style.color = "#155724";
                        banner.innerText = "✅ Reservation Confirmed! Redirecting to your library...";
                        setTimeout(() => {{ window.location.href = "/my-library"; }}, 1200);
                    }} else if (data.status === "failed") {{
                        clearInterval(timer);
                        const banner = document.getElementById("statusBanner");
                        banner.style.background = "#f8d7da";
                        banner.style.color = "#721c24";
                        banner.innerText = "❌ Payment cancelled or failed. Please try again.";
                    }}
                }} catch (err) {{}}
            }}, 3000);
        </script>
        {footer}
    </body>
    </html>
    """


@router.get("/manage-rooms/{product_id}", response_class=HTMLResponse)
def manage_rooms_page(request: Request, product_id: int):
    get_navbar, FOOTER, _ = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        p = session.get(Product, product_id)
        if not p or not author or p.author_id != author.id:
            return HTMLResponse(content="<h1>Unauthorized</h1>", status_code=403)

        rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == p.id)).all()
        rows = ""
        for r in rooms:
            status_badge = (
                f"<span style='color:green; font-weight:bold;'>🟢 {r.available_rooms} / {r.total_rooms} Available</span>"
                if r.available_rooms > 0
                else "<span style='color:red; font-weight:bold;'>🔴 Sold Out</span>"
            )
            rows += f"""
            <tr>
                <td style='padding:10px;'><strong>{r.room_type}</strong><br><small style='color:#7f8c8d;'>{r.amenities or ''}</small></td>
                <td style='padding:10px;'>{r.rate_per_night:,.0f} TZS</td>
                <td style='padding:10px;'>{status_badge}</td>
                <td style='padding:10px;'>
                    <a href='/update-room-stock/{r.id}/1' style='background:#2ecc71; color:white; padding:4px 9px; text-decoration:none; border-radius:4px; font-weight:bold;'>+1 Check-Out</a>
                    <a href='/update-room-stock/{r.id}/-1' style='background:#e74c3c; color:white; padding:4px 9px; text-decoration:none; border-radius:4px; font-weight:bold; margin-left:4px;'>-1 Occupy</a>
                </td>
            </tr>
            """
        if not rows:
            rows = "<tr><td colspan='4' style='padding:12px; color:#7f8c8d;'>No room types added yet. Add Suite, Executive, or Normal below.</td></tr>"

        return f"""
        <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
            {get_navbar(request)}
            <div style="padding:40px 15px; max-width:750px; margin:auto;">
                <div style="background:white; padding:25px; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
                    <h2 style="margin-top:0; color:#2c3e50;">🏨 Live Room Inventory — {p.title}</h2>
                    <p style="color:#7f8c8d;">{p.region or ''} • {p.district or ''} ({p.address or ''})</p>

                    <form action="/manage-rooms/{p.id}" method="POST" style="background:#f8f9fa; padding:15px; border-radius:8px; margin:20px 0;">
                        <h4 style="margin:0 0 10px 0;">Add Room Type / Dining Package</h4>
                        <select name="room_type" required style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;">
                            <option value="Suite">👑 Suite Room</option>
                            <option value="Executive">⭐ Executive Room</option>
                            <option value="Normal">🛏️ Normal / Standard Room</option>
                            <option value="VIP Dining Table">🍽️ Restaurant VIP Table / Buffet</option>
                        </select>
                        <input type="number" name="rate_per_night" required style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;" placeholder="Rate per Night / Booking (TZS)">
                        <input type="number" name="total_rooms" min="1" required style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;" placeholder="Total Number of Available Rooms">
                        <input type="text" name="amenities" style="width:100%; padding:10px; margin-bottom:10px; box-sizing:border-box;" placeholder="Amenities (e.g., AC, Wi-Fi, Breakfast Included, Pool View)">
                        <button type="submit" style="background:#3498db; color:white; border:none; padding:12px; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">+ Save Room Type</button>
                    </form>

                    <div style="overflow-x:auto;">
                        <table border="1" style="width:100%; border-collapse:collapse; text-align:left;">
                            <tr style="background:#2c3e50; color:white;"><th style="padding:10px;">Room Type</th><th style="padding:10px;">Rate</th><th style="padding:10px;">Live Status</th><th style="padding:10px;">Live Update</th></tr>
                            {rows}
                        </table>
                    </div>
                    <br>
                    <a href="/author-dashboard" style="color:#3498db; text-decoration:none; font-weight:bold;">← Back to Dashboard</a>
                </div>
            </div>
            {FOOTER}
        </body></html>
        """


@router.post("/manage-rooms/{product_id}")
def add_hotel_room(
    request: Request,
    product_id: int,
    room_type: str = Form(...),
    rate_per_night: float = Form(...),
    total_rooms: int = Form(...),
    amenities: str = Form(None),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        p = session.get(Product, product_id)
        if not p or not author or p.author_id != author.id:
            return HTMLResponse(content="<h1>Unauthorized</h1>", status_code=403)

        session.add(
            HotelRoom(
                product_id=p.id,
                room_type=room_type,
                rate_per_night=rate_per_night,
                total_rooms=total_rooms,
                available_rooms=total_rooms,
                amenities=amenities,
            )
        )
        session.commit()

    return RedirectResponse(url=f"/manage-rooms/{product_id}", status_code=303)


@router.get("/update-room-stock/{room_id}/{delta}")
def update_room_stock(request: Request, room_id: int, delta: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        room = session.get(HotelRoom, room_id)
        if room:
            product = session.get(Product, room.product_id)
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if product and author and product.author_id == author.id:
                room.available_rooms = max(0, min(room.total_rooms, room.available_rooms + delta))
                session.add(room)
                session.commit()
            return RedirectResponse(url=f"/manage-rooms/{room.product_id}", status_code=303)
    return RedirectResponse(url="/author-dashboard", status_code=303)


@router.get("/hotel/{product_id}", response_class=HTMLResponse)
def hotel_detail_page(request: Request, product_id: int, ref: int = None):
    get_navbar, FOOTER, _ = _shared_ui()
    with Session(engine) as session:
        p = session.get(Product, product_id)
        if not p or p.category != "Hotel":
            return HTMLResponse(
                content=f"{get_navbar(request)}<h2 style='text-align:center; padding:60px 15px;'>Hotel or Restaurant not found.</h2>{FOOTER}",
                status_code=404,
            )

        rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == p.id)).all()
        customer_email = get_signed_cookie(request, "customer_email")
        share_ref_param = ""
        if customer_email:
            cust = session.exec(select(Customer).where(Customer.email == customer_email)).first()
            if cust:
                share_ref_param = f"?ref={cust.id}"

        response = templates.TemplateResponse(
            request=request,
            name="hotel/hotel_detail.html",
            context={
                "navbar": get_navbar(request),
                "footer": FOOTER,
                "product": p,
                "rooms": rooms,
                "share_ref_param": share_ref_param,
            },
        )
        if ref:
            response.set_cookie(key="gophigo_ref", value=str(ref), max_age=86400 * 7)
        return response


@router.get("/book-room/{room_id}", response_class=HTMLResponse)
def book_room_page(request: Request, room_id: int):
    get_navbar, FOOTER, _ = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url=f"/customer-login?next=/book-room/{room_id}", status_code=303)

    with Session(engine) as session:
        room = session.get(HotelRoom, room_id)
        if not room or room.available_rooms <= 0:
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:60px 15px;'><h2>Sorry, this room type is currently Sold Out.</h2><a href='/?category=Hotel'>Browse other hotels</a></div>{FOOTER}",
                status_code=400,
            )
        p = session.get(Product, room.product_id)
        today_iso = date.today().isoformat()

        return f"""
        <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
            {get_navbar(request)}
            <div style="padding:40px 15px;">
                <div style="background:white; padding:30px; border-radius:10px; max-width:450px; margin:auto; box-shadow:0 4px 15px rgba(0,0,0,0.08);">
                    <h2 style="margin-top:0; color:#2c3e50; text-align:center;">Confirm Room Reservation</h2>
                    <p style="text-align:center; color:#7f8c8d;"><strong>{p.title}</strong> — {room.room_type}</p>
                    <p style="text-align:center; color:#2ecc71; font-weight:bold; font-size:18px;">{room.rate_per_night:,.0f} TZS / night ({room.available_rooms} left)</p>

                    <form action="/book-room/{room.id}" method="POST">
                        <label style="font-weight:bold; font-size:13px;">Check-In Date:</label>
                        <input type="date" name="check_in_date" min="{today_iso}" value="{today_iso}" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">

                        <label style="font-weight:bold; font-size:13px;">Number of Nights:</label>
                        <input type="number" name="nights" id="nightsInput" value="1" min="1" max="30" onchange="calcRoomTotal()" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">

                        <label style="font-weight:bold; font-size:13px;">Number of Rooms:</label>
                        <input type="number" name="rooms_booked" id="roomsInput" value="1" min="1" max="{room.available_rooms}" onchange="calcRoomTotal()" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">

                        <label style="font-weight:bold; font-size:13px;">Guest Mobile Money Number:</label>
                        <input type="tel" name="phone" placeholder="e.g. 0754123456" required style="width:100%; padding:10px; margin:6px 0 15px; box-sizing:border-box;">

                        <button id="bookBtn" type="submit" style="background:#2ecc71; color:white; padding:14px; border:none; border-radius:6px; width:100%; font-size:16px; font-weight:bold; cursor:pointer;">Pay {room.rate_per_night:,.0f} TZS</button>
                    </form>
                </div>
            </div>
            <script>
                function calcRoomTotal() {{
                    var rate = {room.rate_per_night};
                    var n = Math.max(1, Number(document.getElementById('nightsInput').value || 1));
                    var r = Math.max(1, Number(document.getElementById('roomsInput').value || 1));
                    document.getElementById('bookBtn').innerText = 'Pay ' + (rate * n * r).toLocaleString() + ' TZS';
                }}
            </script>
            {FOOTER}
        </body></html>
        """


@router.post("/book-room/{room_id}")
def process_room_booking(
    request: Request,
    room_id: int,
    check_in_date: str = Form(...),
    nights: int = Form(1),
    rooms_booked: int = Form(1),
    phone: str = Form(...),
):
    get_navbar, FOOTER, _ = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login", status_code=303)

    if nights < 1 or rooms_booked < 1:
        return HTMLResponse(content="<h1>Invalid nights or room quantity.</h1>", status_code=400)

    if check_in_date < date.today().isoformat():
        return HTMLResponse(
            content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Check-in date cannot be in the past.</h2><a href='/book-room/{room_id}'>Choose a valid date</a></div>{FOOTER}",
            status_code=400,
        )

    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        room = session.get(HotelRoom, room_id)
        if not c or not room or room.available_rooms < rooms_booked:
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:50px;'><h2>Selected rooms are no longer available.</h2><a href='/?category=Hotel'>Browse Hotels</a></div>{FOOTER}",
                status_code=400,
            )

        p = session.get(Product, room.product_id)
        final_amount = float(room.rate_per_night) * nights * rooms_booked
        purchase_ref = str(uuid.uuid4())

        ref_cookie = request.cookies.get("gophigo_ref")
        referrer_id = int(ref_cookie) if (ref_cookie and ref_cookie.isdigit() and int(ref_cookie) != c.id) else None
        commission = round(final_amount * 0.05, 2) if referrer_id else 0.0

        purchase = Purchase(
            customer_id=c.id,
            author_id=p.author_id,
            book_title=f"{p.title} ({room.room_type})",
            format_bought="Hotel",
            room_id=room.id,
            check_in_date=check_in_date,
            nights=nights,
            rooms_booked=rooms_booked,
            phone_number=phone.strip(),
            reference=purchase_ref,
            amount_paid=final_amount,
            referrer_id=referrer_id,
            referral_commission=commission,
            status="pending",
        )
        session.add(purchase)
        session.commit()

        api_key = os.environ.get("SNIPPE_API_KEY")
        if not api_key:
            return HTMLResponse(content="<h1>Payment gateway configuration missing.</h1>", status_code=500)

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        name_parts = c.fullname.split(" ", 1)
        clean_phone = _normalize_tz_phone(phone)

        payload = {
            "phone_number": clean_phone,
            "webhook_url": "https://www.gophigo.co.tz/snippe-webhook",
            "customer": {
                "firstname": name_parts[0],
                "lastname": name_parts[1] if len(name_parts) > 1 else "Guest",
                "email": c.email,
            },
            "business_name": "Gophigo Hospitality",
            "details": {
                "amount": int(final_amount),
                "currency": "TZS",
                "description": f"Booking: {p.title} - {room.room_type}",
            },
            "metadata": {"purchase_reference": purchase_ref},
        }

        try:
            response = requests.post("https://api.snippe.sh/v1/payments", json=payload, headers=headers, timeout=15)
            if response.status_code in [200, 201]:
                data = response.json()
                snippe_ref = data.get("data", {}).get("reference")
                if snippe_ref:
                    purchase.snippe_ref = snippe_ref
                    session.add(purchase)
                    session.commit()

                payment_url = data.get("data", {}).get("checkout_url") or data.get("data", {}).get("payment_url")
                if payment_url:
                    return RedirectResponse(url=payment_url, status_code=303)

                return HTMLResponse(
                    content=_booking_waiting_html(
                        get_navbar(request),
                        FOOTER,
                        final_amount,
                        phone,
                        check_in_date,
                        nights,
                        rooms_booked,
                        purchase_ref,
                    ),
                    status_code=200,
                )

            purchase.status = "failed"
            session.add(purchase)
            session.commit()
            return HTMLResponse(content=f"<h1>Snippe Error</h1><p>{response.text}</p>", status_code=400)
        except Exception as e:
            purchase.status = "failed"
            session.add(purchase)
            session.commit()
            return HTMLResponse(content=f"<h1>Connection Error</h1><p>{str(e)}</p>", status_code=500)


@router.get("/edit-hotel/{product_id}", response_class=HTMLResponse)
def edit_hotel_page(request: Request, product_id: int):
    get_navbar, FOOTER, TZ_REGIONS_DISTRICTS = _shared_ui()
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        p = session.get(Product, product_id)
        if not p or not author or p.author_id != author.id or p.category != "Hotel":
            return HTMLResponse(content="<h1>Unauthorized</h1>", status_code=403)

        reg_opts = "".join(
            f'<option value="{r}" {"selected" if p.region == r else ""}>{r}</option>'
            for r in sorted(TZ_REGIONS_DISTRICTS.keys())
        )
        dist_opts = ""
        if p.region and p.region in TZ_REGIONS_DISTRICTS:
            dist_opts = "".join(
                f'<option value="{d}" {"selected" if p.district == d else ""}>{d}</option>'
                for d in TZ_REGIONS_DISTRICTS[p.region]
            )

        return f"""
        <html><body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
            {get_navbar(request)}
            <div style="padding:40px 15px; max-width:560px; margin:auto;">
                <div style="background:white; padding:28px; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
                    <h2 style="margin-top:0; color:#2c3e50;">🏨 Update Hotel / Restaurant Details</h2>
                    <form action="/edit-hotel/{p.id}" method="POST" enctype="multipart/form-data">
                        <label style="font-size:13px; font-weight:bold;">Property Name:</label>
                        <input type="text" name="title" value="{p.title}" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">

                        <label style="font-size:13px; font-weight:bold;">Venue Type:</label>
                        <select name="venue_type" style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">
                            <option value="Hotel" {"selected" if p.venue_type == "Hotel" else ""}>🏨 Hotel</option>
                            <option value="Lodge & Apartments" {"selected" if p.venue_type == "Lodge & Apartments" else ""}>🏡 Lodge &amp; Serviced Apartments</option>
                            <option value="Restaurant" {"selected" if p.venue_type == "Restaurant" else ""}>🍽️ Restaurant &amp; Lounge</option>
                        </select>

                        <label style="font-size:13px; font-weight:bold;">Region:</label>
                        <select name="region" id="editRegion" onchange="loadEditDistricts()" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">
                            {reg_opts}
                        </select>

                        <label style="font-size:13px; font-weight:bold;">District:</label>
                        <select name="district" id="editDistrict" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">
                            {dist_opts}
                        </select>

                        <label style="font-size:13px; font-weight:bold;">Street / Landmark Address:</label>
                        <input type="text" name="address" value="{p.address or ''}" style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">

                        <label style="font-size:13px; font-weight:bold;">Starting Rate (TZS):</label>
                        <input type="number" name="price" value="{p.price:.0f}" required style="width:100%; padding:10px; margin:6px 0 12px; box-sizing:border-box;">

                        <label style="font-size:13px; font-weight:bold;">Replace Main Photo (Optional):</label>
                        <input type="file" name="cover" accept="image/*" style="width:100%; padding:8px 0 14px;">

                        <div style="margin: 12px 0; display: flex; align-items: flex-start; gap: 10px; background:#fff8e1; padding:10px; border-radius:6px;">
                            <input type="checkbox" name="confirm_owner" value="yes" required style="margin-top:4px;">
                            <label style="font-size:12px; color:#333;">I confirm these updates are accurate and I take full responsibility as the property operator.</label>
                        </div>

                        <button type="submit" style="background:#2ecc71; color:white; border:none; padding:13px; width:100%; border-radius:6px; font-weight:bold; cursor:pointer;">Save Property Updates</button>
                    </form>
                    <br>
                    <a href="/manage-rooms/{p.id}" style="color:#3498db; font-weight:bold; text-decoration:none;">🛏️ Manage Suite / Executive / Normal Rooms →</a>
                </div>
            </div>
            <script>
                const tzEditData = {json.dumps(TZ_REGIONS_DISTRICTS)};
                function loadEditDistricts() {{
                    var reg = document.getElementById('editRegion').value;
                    var distSel = document.getElementById('editDistrict');
                    distSel.innerHTML = '';
                    (tzEditData[reg] || []).forEach(function(d) {{
                        var opt = document.createElement('option');
                        opt.value = d; opt.text = d;
                        distSel.appendChild(opt);
                    }});
                }}
            </script>
            {FOOTER}
        </body></html>
        """


@router.post("/edit-hotel/{product_id}")
def save_hotel_updates(
    request: Request,
    product_id: int,
    title: str = Form(...),
    venue_type: str = Form(...),
    region: str = Form(...),
    district: str = Form(...),
    address: str = Form(None),
    price: float = Form(...),
    cover: UploadFile = File(None),
    confirm_owner: str = Form(None),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email or not confirm_owner:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        p = session.get(Product, product_id)
        if not p or not author or p.author_id != author.id:
            return HTMLResponse(content="<h1>Unauthorized</h1>", status_code=403)

        p.title = title.strip()
        p.venue_type = venue_type
        p.region = region
        p.district = district
        p.address = address.strip() if address else None
        p.price = price
        if cover and cover.filename:
            p.cover_image = cloudinary.uploader.upload(
                cover.file, folder="gophigo_covers", resource_type="image"
            ).get("secure_url")

        session.add(p)
        session.commit()

    return RedirectResponse(url="/author-dashboard", status_code=303)
