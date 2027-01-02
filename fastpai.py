import asyncio  
import base64
from datetime import date, datetime, timedelta, timezone
from io import BytesIO      
import json          
import os                          
import random                                     
from typing import Optional                     
import uuid              
import cloudinary 
import cloudinary.uploader
from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
import qrcode
from sqlalchemy import text
from sqlmodel import Field, SQLModel, Session, select

from bus_worker import start_bus_deadline_loop
from database import engine, run_safe_schema_migrations
from models import (
    Author,
    AvailabilityBlock,
    BusSeatHold,
    Customer,
    FunTicketTier,
    HotelRoom,
    Product,
    Purchase,
    RestaurantMenuItem,
    Review,
)
from routers.admin import router as admin_router
from routers.affiliate import router as affiliate_router
from routers.analytics import router as analytics_router
from routers.auth import router as auth_router
from routers.creator import router as creator_router
from routers.hospitality import router as hospitality_router
from routers.payments import router as payments_router
from routers.payouts import router as payouts_router
from routers.promotions import router as promotions_router
from routers.reviews import router as reviews_router
from routers.seo import router as seo_router
from routers.staff import router as staff_router
from routers.storefront import router as storefront_router
from routers.ussd import router as ussd_router
from security import get_signed_cookie

app = FastAPI(title="GOPHIGO PLATFORM")
templates = Jinja2Templates(directory="templates")
app.include_router(payouts_router)
app.include_router(seo_router)
app.include_router(reviews_router)
app.include_router(affiliate_router)
app.include_router(auth_router)
app.include_router(payments_router)
app.include_router(admin_router) 
app.include_router(hospitality_router)
app.include_router(staff_router)
app.include_router(ussd_router)
app.include_router(promotions_router)
app.include_router(analytics_router) 
cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
)

TZ_REGIONS_DISTRICTS = {
    "Arusha": ["Arusha City", "Arusha DC", "Karatu", "Longido", "Meru", "Monduli", "Ngorongoro"],
    "Dar es Salaam": ["Ilala", "Kigamboni", "Kinondoni", "Temeke", "Ubungo"],
    "Dodoma": ["Bahi", "Chamwino", "Chemba", "Dodoma City", "Kondoa", "Kongwa", "Mpwapwa"],
    "Geita": ["Bukombe", "Chato", "Geita Town", "Geita DC", "Mbogwe", "Nyang'hwale"],
    "Iringa": ["Iringa Municipal", "Iringa DC", "Kilolo", "Mafinga Town", "Mufindi"],
    "Kagera": ["Biharamulo", "Bukoba Municipal", "Bukoba DC", "Karagwe", "Kyerwa", "Missenyi", "Muleba", "Ngara"],
    "Katavi": ["Mlele", "Mpanda Municipal", "Mpanda DC", "Tanganyika"],
    "Kigoma": ["Buhigwe", "Kakonko", "Kasulu Town", "Kasulu DC", "Kibondo", "Kigoma Ujiji", "Kigoma DC", "Uvinza"],
    "Kilimanjaro": ["Hai", "Moshi Municipal", "Moshi DC", "Mwanga", "Rombo", "Same", "Siha"],
    "Lindi": ["Kilwa", "Lindi Municipal", "Liwale", "Mtama", "Nachingwea", "Ruangwa"],
    "Manyara": ["Babati Town", "Babati DC", "Hanang", "Kiteto", "Mbulu", "Simanjiro"],
    "Mara": ["Bunda Town", "Bunda DC", "Butiama", "Musoma Municipal", "Musoma DC", "Rorya", "Serengeti", "Tarime Town", "Tarime DC"],
    "Mbeya": ["Busokelo", "Chunya", "Kyela", "Mbarali", "Mbeya City", "Mbeya DC", "Rungwe"],
    "Mjini Magharibi": ["Magharibi A", "Magharibi B", "Mjini"],
    "Morogoro": ["Gairo", "Ifakara Town", "Kilombero", "Kilosa", "Malinyi", "Morogoro Municipal", "Morogoro DC", "Mvomero", "Ulanga"],
    "Mtwara": ["Masasi Town", "Masasi DC", "Mtwara Municipal", "Mtwara DC", "Nanyamba", "Nanyumbu", "Newala", "Tandahimba"],
    "Mwanza": ["Buchosa", "Ilemela", "Kwimba", "Magu", "Misungwi", "Nyamagana", "Sengerema", "Ukerewe"],
    "Njombe": ["Ludewa", "Makambako Town", "Makete", "Njombe Town", "Njombe DC", "Wanging'ombe"],
    "Pemba Kaskazini": ["Micheweni", "Wete"],
    "Pemba Kusini": ["Chake Chake", "Mkoani"],
    "Pwani": ["Bagamoyo", "Chalinze", "Kibaha Town", "Kibaha DC", "Kibiti", "Kisarawe", "Mafia", "Mkuranga", "Rufiji"], 
    "Rukwa": ["Kalambo", "Nkasi", "Sumbawanga Municipal", "Sumbawanga DC"],
    "Ruvuma": ["Madaba", "Mbinga Town", "Mbinga DC", "Namtumbo", "Nyasa", "Songea Municipal", "Songea DC", "Tunduru"],
    "Shinyanga": ["Kahama Municipal", "Kishapu", "Msalala", "Shinyanga Municipal", "Shinyanga DC", "Ushetu"],
    "Simiyu": ["Bariadi", "Busega", "Itilima", "Maswa", "Meatu"],
    "Singida": ["Ikungi", "Iramba", "Itigi", "Manyoni", "Mkalama", "Singida Municipal", "Singida DC"],
    "Songwe": ["Ileje", "Mbozi", "Momba", "Songwe DC", "Tunduma Town"],
    "Tabora": ["Igunga", "Kaliua", "Nzega Town", "Nzega DC", "Sikonge", "Tabora Municipal", "Urambo", "Uyui"],
    "Tanga": ["Handeni Town", "Handeni DC", "Kilindi", "Korogwe Town", "Korogwe DC", "Lushoto", "Mkinga", "Muheza", "Pangani", "Tanga City"],
    "Unguja Kaskazini": ["Kaskazini A", "Kaskazini B"],
    "Unguja Kusini": ["Kati", "Kusini"],
}
run_safe_schema_migrations()
class LipaPolepoleEvent(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organizer_id: int = Field(index=True)
    title: str                                  # Mfano: Zanzibar VIP Yacht Cruise 2027
    category: str = Field(default="Vacation")   # Cruise, Vacation, Concert, Football
    location: str
    total_price: float                          # Bei kamili (mfano 600,000)
    min_deposit_pct: float = Field(default=20.0) # Malipo ya awali (%)
    min_installment: float = Field(default=10000.0)
    cover_image: Optional[str] = None
    description: Optional[str] = None
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class LipaPolepoleCohort(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True) 
    event_id: int = Field(index=True)
    cohort_name: str                            # Mfano: "Msimu wa Machi 2027"
    event_date: date                            # Tarehe halisi ya tukio
    cutoff_days: int = Field(default=14)        # Siku za mwisho kukamilisha 100%
    capacity: int = Field(default=100)
    confirmed_count: int = Field(default=0)
    sequence_order: int = Field(default=1)      # 1=Machi, 2=Juni, 3=Julai, 4=Desemba
    is_open: bool = Field(default=True)

class LipaPolepolePlan(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    plan_code: str = Field(unique=True, index=True)  # Mfano: LPP-8924 (kwa Web & USSD)
    user_id: Optional[int] = Field(default=None, index=True)
    customer_name: str
    phone_number: str = Field(index=True)
    event_id: int = Field(index=True)
    cohort_id: int = Field(index=True)
    target_amount: float
    amount_paid: float = Field(default=0.0)
    status: str = Field(default="active")       # active, completed, rolled_over, redeemed
    rollover_count: int = Field(default=0)
    ticket_code: Optional[str] = None           # Inafunguka akifika 100%
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class LipaPolepoleInstallment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(index=True)
    reference: str = Field(unique=True, index=True)
    amount: float
    gophigo_fee: float = Field(default=0.0)     # 5% ya Gophigo
    organizer_share: float = Field(default=0.0) # 95% ya Mwandaaji 
    channel: str = Field(default="WEB")         # WEB au USSD
    status: str = Field(default="pending")      # pending, paid
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class VipAuctionItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organizer_id: int = Field(default=1)
    title: str
    category: str = Field(default="Football Derby")
    location: str
    cover_image: Optional[str] = None
    description: Optional[str] = None
    starting_price: float = Field(default=100000.0)
    min_increment: float = Field(default=10000.0)
    ends_at: Optional[datetime] = None                  # Muda wa kufunga (mfano masaa 24 kabla ya mechi)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VipBidderTotal(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    auction_id: int = Field(index=True)
    account_number: str = Field(index=True)             # GPH-1001
    bidder_type: str = Field(default="Male")            # Male -> King | Female -> Queen | Company -> Champion
    bidder_name: str
    total_paid: float = Field(default=0.0)              # Jumla ya malipo yote (Simu + Benki)
    media_code: Optional[str] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VipBidPayment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    auction_id: int = Field(index=True)
    account_number: str = Field(index=True)             # GPH-1001
    bidder_type: str = Field(default="Male")
    bidder_name: str
    phone_number: str
    payment_method: str = Field(default="Mobile")       # Mobile (Snippe) | Bank
    amount: float
    partner_share: float = Field(default=0.0)           # 50% Mwandaaji / TFF
    gophigo_fee: float = Field(default=0.0)             # 40% GOPHIGO
    media_share: float = Field(default=0.0)             # 10% Vyombo vya Habari
    media_code: Optional[str] = None
    payment_ref: str = Field(index=True)
    snippe_reference: Optional[str] = None
    bank_receipt_url: Optional[str] = None
    status: str = Field(default="Pending")              # Pending | Pending-Bank | Paid | Rejected
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
class ShopItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(index=True)          # ID ya Duka / Supermarket (Product.id)
    sku: Optional[str] = None                    # Mfano: SM-001
    item_name: str
    category_tag: str = Field(default="General") # Vinywaji, Nguo, Vyakula, Electronics
    unit: str = Field(default="Pcs")             # Pcs, Kg, Lita, Chupa, Katoni
    price: float
    compare_price: Optional[float] = None
    weight_kg: float = Field(default=0.5)
    variants: Optional[str] = None               # Rangi / Saizi (mfano: Nyekundu, Nyeusi, Standard)
    stock_qty: int = Field(default=20)
    image_url: Optional[str] = None
    is_available: bool = Field(default=True)
    
SQLModel.metadata.create_all(engine)
with engine.begin() as conn:
    alter_statements = [
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS gophigo_fee FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS partner_share FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS payout_status VARCHAR DEFAULT 'pending';",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS payout_ref VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS room_id INTEGER;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS check_in_date VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS nights INTEGER DEFAULT 1;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS rooms_booked INTEGER DEFAULT 1;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS check_out_date VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS initial_partner_payout FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS escrow_held FLOAT DEFAULT 0.0;",
        "ALTER TABLE gophigomemberaccount ADD COLUMN IF NOT EXISTS password_hash VARCHAR;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS event_id INTEGER;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS account_number VARCHAR;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS customer_name VARCHAR;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS phone_number VARCHAR;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS season_label VARCHAR DEFAULT 'Msimu wa 1';",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS payment_method VARCHAR DEFAULT 'Mobile';",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS payment_ref VARCHAR;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS bank_receipt_url VARCHAR;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS amount_paid FLOAT DEFAULT 0.0;",
        "ALTER TABLE lipapolepoleinstallment ADD COLUMN IF NOT EXISTS partner_share FLOAT DEFAULT 0.0;",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS payout_method VARCHAR DEFAULT 'Lipa Namba - M-Pesa';",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS payout_account VARCHAR;",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS payout_account_name VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS payout_method VARCHAR DEFAULT 'Lipa Namba - M-Pesa';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS payout_account VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS payout_account_name VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS gallery_images TEXT DEFAULT '[]';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS region_code VARCHAR DEFAULT 'DAR';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS ussd_short_name VARCHAR;",
        "ALTER TABLE hotelroom ADD COLUMN IF NOT EXISTS commission_percent FLOAT DEFAULT 12.0;",
        "ALTER TABLE hotelroom ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS latitude FLOAT;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS longitude FLOAT;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS contact_phone VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS fulfillment_type VARCHAR DEFAULT 'Delivery';",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS vehicle_type VARCHAR DEFAULT 'Bodaboda';",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS delivery_address VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS order_details TEXT;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS delivery_otp VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS delivery_fare FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS rider_share FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS rider_name VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS rider_phone VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS rider_lat FLOAT;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS rider_lng FLOAT;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS delivery_status VARCHAR DEFAULT 'preparing';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS region VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS district VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS route_from VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS route_to VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS departure_time VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS total_seats INTEGER DEFAULT 45;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS seat_numbers VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS hall_capacity INTEGER DEFAULT 0;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS deposit_percent INTEGER DEFAULT 30;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS shipping_zone VARCHAR DEFAULT 'Local';",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS total_weight_kg FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS event_date VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS ticket_code VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS payment_plan VARCHAR DEFAULT 'full';",
        "ALTER TABLE shopitem ADD COLUMN IF NOT EXISTS sku VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS car_make VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS car_model VARCHAR;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS car_year INTEGER;",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS car_condition VARCHAR DEFAULT 'Used';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS transmission VARCHAR DEFAULT 'Automatic';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS fuel_type VARCHAR DEFAULT 'Petrol';",
        "ALTER TABLE product ADD COLUMN IF NOT EXISTS mileage_km INTEGER DEFAULT 0;",
        "ALTER TABLE shopitem ADD COLUMN IF NOT EXISTS unit VARCHAR DEFAULT 'Pcs';",
        "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS product_id INTEGER;",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS account_type VARCHAR DEFAULT 'individual';",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS payout_bank_name VARCHAR;",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS brella_number VARCHAR;",
        "ALTER TABLE author ADD COLUMN IF NOT EXISTS brella_document_url VARCHAR;",
    ]
    for stmt in alter_statements:
        try:
            conn.execute(text(stmt))
        except Exception as e:
            print(f"Column migration notice: {e}")
with Session(engine) as session:
    if not session.exec(select(Product)).first():
        for a in session.exec(select(Author)).all():
            session.add(
                Product(
                    author_id=a.id,
                    title=a.book_title,
                    category="Book",
                    price=a.ebook_price,
                    cover_image=a.cover_image,
                    file_url=a.pdf_file,
                    product_code=a.book_id or f"GOP-2026-{a.id:04d}",
                    status=a.book_status or "Approved",
                )
            )
        session.commit()
    
FOOTER = '<footer style="background-color: #2c3e50; color: white; text-align: center; padding: 20px; margin-top: 50px; font-family: Poppins, Arial, sans-serif;"><p>&copy; 2026 GOPHIGO STORE. All rights reserved.</p></footer>'
class GophigoMemberAccount(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    account_number: str = Field(unique=True, index=True)  # Mfano: GPH-1001
    full_name: str
    account_type: str = Field(default="Male")           # Male | Female | Company
    phone_number: str = Field(index=True)
    email: Optional[str] = None
    password_hash: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
def get_navbar(request: Request) -> str:
    a = get_signed_cookie(request, "author_email")
    c = get_signed_cookie(request, "customer_email")
    e = get_signed_cookie(request, "employee_email")
    ad = get_signed_cookie(request, "admin_session")
    link_style = "text-decoration: none; white-space: nowrap; font-size: 13px;"
    links = ""
    partner_slug = ""

    if a:
        with Session(engine) as s_nav:
            author = s_nav.exec(select(Author).where(Author.email == a)).first()
            if author:
                partner_slug = author.author_reg_no or str(author.id)

        links += f'<a href="/author-dashboard" style="color: #3498db; font-weight: bold; {link_style}">Dashboard</a>'
        links += f"""
        <select onchange="if(this.value) window.location.href=this.value;" style="background:#16a34a; color:#ffffff; border:1px solid #4ade80; border-radius:6px; padding:5px 10px; font-weight:bold; font-size:12.5px; cursor:pointer;">
            <option value="">📤 Upload ▾</option>
            <option value="/author/showroom">🚗 Showroom / Gari (Car)</option>
            <option value="/author/hardware">🧱 Hardware Store (Vifaa)</option>
            <option value="/author/upload-book">📚 Kitabu (Book)</option>
            <option value="/author/stays">🏨 Hotel &amp; Apartment</option>
            <option value="/author/restaurants">🍽️ Restaurant &amp; Delivery</option>
            <option value="/author/halls">🏛️ Event Hall</option>
            <option value="/author/buses">🚌 Basi (Bus)</option>
            <option value="/author/fun">🎡 Fun &amp; Pools</option>
            <option value="/author/lipapolepole">🎯 LipaPolepole</option>
            <option value="/author/shops">🛒 Supermarket / Duka</option>
        </select>
        """
        links += f'<a href="/payouts" style="color: #2ecc71; font-weight: bold; {link_style}">💰 Wallet</a>'
        if partner_slug:
            links += f'<a href="/partner/{partner_slug}" style="color: #1abc9c; font-weight: bold; {link_style}">🏪 My Store</a>'
        links += f'<a href="/logout" style="color: #e74c3c; {link_style}">Logout</a>'
    elif c:   
        links += f'<a href="/my-library" style="color: #2ecc71; font-weight: bold; {link_style}">My Library</a>'
        links += f'<a href="/payouts" style="color: #f1c40f; font-weight: bold; {link_style}">💸 Affiliate</a>'
        links += f'<a href="/affiliate" style="color: #00cec9; font-weight: bold; {link_style}">🤝 Earn</a>'
        links += f'<a href="/customer-logout" style="color: #e74c3c; {link_style}">Logout</a>'
    elif e:
        links += f'<a href="/employee-dashboard" style="color: #f39c12; font-weight: bold; {link_style}">Staff Dashboard</a>'
        links += f'<a href="/employee-logout" style="color: #e74c3c; {link_style}">Logout</a>'
    elif ad:
        links += f'<a href="/admin" style="color: #e74c3c; font-weight: bold; {link_style}">Admin Home</a>'
        links += f"""
        <select onchange="if(this.value) window.location.href=this.value;" style="background:#1a252f; color:#f1c40f; border:1px solid #f1c40f; border-radius:6px; padding:4px 8px; font-weight:bold; font-size:12.5px; cursor:pointer;">
            <option value="">🏢 Approve Services ▾</option>
            <option value="/admin/showroom">🚗 Cars &amp; Showroom</option>
            <option value="/admin/hardware">🧱 Hardware Stores</option>
            <option value="/admin/books">📚 Books (Vitabu)</option>
            <option value="/admin/stays">🏨 Hotels &amp; Apartments</option>
            <option value="/admin/restaurants">🍽️ Restaurants</option>
            <option value="/admin/venues">🏛️ Halls, Fun &amp; Buses</option>
            <option value="/admin/shops">🛒 Supermarkets &amp; Maduka</option>
            <option value="/admin/lipapolepole">🎯 LipaPolepole</option>
        </select>
        """
        links += f'<a href="/admin/payouts" style="color: #2ecc71; font-weight: bold; {link_style}">💸 Payouts</a>'
        links += f'<a href="/admin/reports" style="color: #3498db; font-weight: bold; {link_style}">📊 Reports</a>'
        links += f'<a href="/admin-logout" style="color: #95a5a6; {link_style}">Logout</a>'
    else:
        links += f'<a href="/author-portal" style="color: white; {link_style}">Author Portal</a>'
        links += f'<a href="/customer-login" style="color: white; {link_style}">Customer Login</a>'
        links += f'<a href="/employee-login" style="color: #f39c12; font-weight: bold; {link_style}">Staff Login</a>'

    return (
        '<nav style="background-color: #2c3e50; padding: 12px 16px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; font-family: Poppins, sans-serif;">'
        '<div style="font-size: 21px; font-weight: bold;"><a href="/" style="color: white; text-decoration: none;">🛍️ GOPHIGO STORE</a></div>'
        f'<div style="display: flex; align-items: center; gap: 12px; flex-wrap: nowrap; overflow-x: auto;">{links}</div></nav>'
    )


@app.get("/health")
def healthcheck():
    return {"status": "ok", "service": "gophigo"}

@app.get("/manifest.json")
def pwa_manifest():
    return JSONResponse(
        content={
            "name": "Gophigo Store",
            "short_name": "Gophigo",
            "description": "Books, Music, Movies, Newspapers, Hotels & Bus Tickets across Tanzania.",
            "start_url": "/",
            "display": "standalone",
            "background_color": "#2c3e50",
            "theme_color": "#2c3e50",
            "orientation": "portrait",
            "icons": [
                {
                    "src": "https://ui-avatars.com/api/?name=G&background=2c3e50&color=f1c40f&size=192&bold=true&format=png",
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": "https://ui-avatars.com/api/?name=G&background=2c3e50&color=f1c40f&size=512&bold=true&format=png",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
            ],
        },
        media_type="application/manifest+json",
    )


@app.middleware("http")
async def capture_referral_cookie(request: Request, call_next):
    response = await call_next(request)
    ref_param = request.query_params.get("ref")
    if ref_param and ref_param.isdigit():
        response.set_cookie(
            key="gophigo_ref",
            value=ref_param,
            max_age=30 * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
        )
    return response


@app.get("/sw.js")
def pwa_service_worker():
    js_code = """
    self.addEventListener('install', (event) => {
        self.skipWaiting();
    });
    self.addEventListener('activate', (event) => {
        event.waitUntil(clients.claim());
    });
    self.addEventListener('fetch', (event) => {
        event.respondWith(fetch(event.request));
    });
    """
    return Response(content=js_code.strip(), media_type="application/javascript")
@app.get("/", response_class=HTMLResponse)
def store(request: Request, search: str = None, category: str = "Book", region: str = None, district: str = None):
    districts = TZ_REGIONS_DISTRICTS.get(region, []) if (region and region in TZ_REGIONS_DISTRICTS) else []
    cards = []

    with Session(engine) as session:
        if category in ("Hotel", "Apartment"):
            query = select(Product).where(
                Product.status == "Approved",
                Product.is_hidden == False,
                Product.category.in_(["Hotel", "Apartment"]),
            )
            if region:
                query = query.where(Product.region == region)
            if district:
                query = query.where(Product.district == district)
        else:
            query = select(Product).where(
                Product.status == "Approved",
                Product.is_hidden == False,
                Product.category == category,
            )

        if search:
            query = query.where(Product.title.contains(search))

        for p in session.exec(query).all():
            author = session.get(Author, p.author_id)
            author_name = p.cast_or_artist or (author.fullname if author else "Gophigo")

            reviews = session.exec(select(Review).where(Review.author_id == p.author_id)).all()
            avg = sum(r.rating for r in reviews) / len(reviews) if reviews else 0
            stars = "★" * int(round(avg)) if reviews else "New Release"

            top_vip = None
            try:
                vip_list = session.exec(
                    select(Purchase).where(
                        Purchase.book_title == p.title,
                        Purchase.author_id == p.author_id,
                        Purchase.status == "paid",
                    )
                ).all()
                vip_list = [
                    x for x in vip_list
                    if (getattr(x, "supporter_tier", "Standard") or "Standard") != "Standard"
                ]
                if vip_list:
                    vip_list.sort(key=lambda x: float(getattr(x, "amount_paid", 0) or 0), reverse=True)
                    king_purchase = vip_list[0]
                    fan = session.get(Customer, king_purchase.customer_id)
                    fan_name = fan.fullname if (fan and fan.fullname) else "VIP Fan"
                    default_avatar = f"https://ui-avatars.com/api/?name={fan_name.replace(' ', '+')}&background=f1c40f&color=1a252f&bold=true"
                    top_vip = {
                        "name": fan_name,
                        "avatar": (fan.avatar_url if (fan and getattr(fan, "avatar_url", None)) else default_avatar),
                        "amount": f"{float(getattr(king_purchase, 'amount_paid', 0) or 0):,.0f}",
                    }
            except Exception as e:
                session.rollback()
                print("VIP lookup error:", e)

            if p.category == "Manual":
                extra_info = f"{p.institution or ''} | {p.course_code or ''}".strip(" |")
            elif p.category == "Restaurant":
                extra_info = f"Delivery & Dine-In • {p.district or ''}, {p.region or ''}".strip(" •,")    
            elif p.category == "Law":
                extra_info = "Law & Manual"
            elif p.category == "Newspaper":
                extra_info = "News & Article"
            elif p.category == "Ticket":
                extra_info = "Event Ticket"
            elif category in ("Hall", "Fun", "Shop"): 
                extra_info = f"{p.category} • {p.district or ''}, {p.region or ''}".strip(" •,")
            elif p.category in ("Hotel", "Apartment"):
                extra_info = f"{p.category} • {p.district or ''}, {p.region or ''}".strip(" •,")
            elif p.category == "Media":
                m_type = p.media_type or "Premiere Media"
                dur = f" • {p.duration}" if p.duration else ""
                extra_info = f"{m_type}{dur}"
            else:
                extra_info = p.category

            cards.append({
                "id": p.id,
                "title": p.title,
                "category": p.category,
                "cover_image": p.cover_image,
                "author_name": author_name,
                "stars": stars,
                "extra_info": extra_info,
                "price_display": f"{p.price:,.0f}",
                "trailer_url": p.trailer_url if p.category == "Media" else None,
                "top_vip": top_vip,
            })

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "navbar": get_navbar(request),
            "footer": FOOTER,
            "category": category,
            "search": search,
            "region": region,
            "district": district,
            "regions": sorted(TZ_REGIONS_DISTRICTS.keys()),
            "districts": districts,
            "cards": cards,
        },
    )
def is_lipa_polepole_allowed(category: str = "") -> bool:
    cat = (category or "").strip().lower()
    blocked_keywords = (
        "book", "ebook", "pdf", "newspaper", "gazeti",
        "music", "video", "audio", "media", "film", "movie",
        "restaurant", "food",
    )
    return not any(k in cat for k in blocked_keywords)
@app.get("/checkout-product/{product_id}", response_class=HTMLResponse)
def checkout_product(request: Request, product_id: int):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url=f"/customer-login?next=/checkout-product/{product_id}", status_code=303)

    with Session(engine) as session:
        p = session.get(Product, product_id)
        if not p:
            return HTMLResponse(
                content=f"{get_navbar(request)}<h2 style='text-align:center; padding:60px 15px;'>Product not found.</h2>{FOOTER}",
                status_code=404,
            )

        cover = p.cover_image if p.cover_image else "https://via.placeholder.com/180x250?text=No+Cover"
        base_price = float(p.price or 0)

        vip_purchases = session.exec(
            select(Purchase).where(
                Purchase.book_title == p.title,
                Purchase.author_id == p.author_id,
                Purchase.status == "paid",
                Purchase.supporter_tier != "Standard",
            )
        ).all()

        vip_purchases.sort(key=lambda x: float(x.amount_paid or 0), reverse=True)

        supporters = []
        for idx, vp in enumerate(vip_purchases[:10], start=1):
            fan = session.get(Customer, vp.customer_id)
            amt = float(vp.amount_paid or 0)
            fan_name = fan.fullname if (fan and fan.fullname) else "VIP Fan"
            default_avatar = f"https://ui-avatars.com/api/?name={fan_name.replace(' ', '+')}&background=f1c40f&color=1a252f&bold=true"
            supporters.append({
                "rank": idx,
                "name": fan_name,
                "avatar": (fan.avatar_url if (fan and getattr(fan, "avatar_url", None)) else default_avatar),
                "amount": f"{amt:,.0f}",
                "icon": "👑" if idx == 1 else ("🥈" if idx == 2 else ("🥉" if idx == 3 else "⭐")),
            })

        top_vip_amount = float(vip_purchases[0].amount_paid or 0) if vip_purchases else 0

        return templates.TemplateResponse(
            request=request,
            name="checkout/product_checkout.html",
            context={
                "navbar": get_navbar(request),
                "footer": FOOTER,
                "product": p,
                "cover": cover,
                "base_price": base_price,
                "vip_price": base_price * 2,
                "exec_price": base_price * 5,
                "is_media_tiered": p.category == "Media" and base_price > 0,
                "lipa_polepole_allowed": is_lipa_polepole_allowed(p.category),
                "supporters": supporters,
                "top_vip_amount": top_vip_amount,
            },
        )

@app.get("/my-library", response_class=HTMLResponse)
def my_library(request: Request):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login?next=/my-library", status_code=303)

    with Session(engine) as session:
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        if not c:
            return RedirectResponse(url="/customer-login?next=/my-library", status_code=303)

        raw_purchases = session.exec(
            select(Purchase).where(Purchase.customer_id == c.id, Purchase.status == "paid")
        ).all()

        seen = set()
        items = []
        for p in raw_purchases:
            key = (p.book_title, p.format_bought)
            if p.format_bought not in ["Ticket", "Hotel"] and key in seen:
                continue
            seen.add(key)

            product = session.exec(
                select(Product).where(Product.title == p.book_title, Product.author_id == p.author_id)
            ).first()
            cover = product.cover_image if (product and product.cover_image) else "https://via.placeholder.com/180x250?text=Gophigo"
            media_url = (p.pdf_file or (product.file_url if product else "") or "").strip()

            qr_b64 = ""
            kind = p.format_bought or "Book"
            if product and product.category == "Ticket":
                kind = "Ticket"
                qr = qrcode.QRCode(version=1, box_size=10, border=5)
                qr.add_data(f"EVENT:{product.product_code}|TICKET:{p.reference}")
                qr.make(fit=True)
                img = qr.make_image(fill_color="black", back_color="white")
                buffered = BytesIO()
                img.save(buffered, format="PNG")
                qr_b64 = base64.b64encode(buffered.getvalue()).decode()
            elif (
                (product and product.category in ["Media", "Music", "Video"])
                or any(ext in media_url.lower() for ext in [".mp4", ".mov", ".mkv", ".webm", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".ogg"])
                or any(ext in (p.format_bought or "").lower() for ext in ["media", "video", "audio", "music", "film", "movie"])
            ):
                kind = "Media"

            items.append({
                "purchase_id": p.id,
                "title": p.book_title,
                "cover": cover,
                "kind": kind,
                "file_url": media_url,
                "qr_b64": qr_b64,
                "short_ref": (p.reference or "")[:8],
                "check_in_date": p.check_in_date,
                "nights": p.nights,
                "region": p.region,
            })

        return templates.TemplateResponse(
            request=request,
            name="dashboards/customer_library.html",
            context={
                "navbar": get_navbar(request),
                "footer": FOOTER,
                "items": items,
            },
        )


@app.get("/download-media/{purchase_id}")
def download_purchased_media(request: Request, purchase_id: int):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login?next=/my-library", status_code=303)

    with Session(engine) as session:
        customer = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        purchase = session.get(Purchase, purchase_id)
        if not customer or not purchase or purchase.customer_id != customer.id:
            return HTMLResponse("<h3>Unauthorized or file not found.</h3>", status_code=403)

        if str(purchase.status or "").lower() not in ["paid", "completed", "success"]:
            return RedirectResponse(url="/my-library", status_code=303)

        file_url = (purchase.pdf_file or "").strip()
        if not file_url:
            product = session.exec(
                select(Product).where(Product.title == purchase.book_title, Product.author_id == purchase.author_id)
            ).first()
            file_url = (product.file_url if product else "").strip()

        if not file_url:
            return HTMLResponse("<h3>No file attached to this purchase. Contact support.</h3>", status_code=404)

        if "res.cloudinary.com" in file_url and "/upload/" in file_url and "fl_attachment" not in file_url:
            download_url = file_url.replace("/upload/", "/upload/fl_attachment/", 1)
            return RedirectResponse(url=download_url, status_code=302)

        return RedirectResponse(url=file_url, status_code=302)

@app.get("/author/upload-book", response_class=HTMLResponse)
def author_upload_book_page(request: Request, msg: str = "", err: str = ""):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/upload-book", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/upload-book", status_code=303)

        books = session.exec(
            select(Product)
            .where(Product.author_id == author.id, Product.category == "Book")
            .order_by(Product.id.desc())
        ).all()

        book_rows = ""
        for b in books:
            st_val = getattr(b, "status", None) or "Pending Review"
            st_color = "#16a34a" if st_val == "Approved" else ("#dc2626" if st_val == "Rejected" else "#d97706")
            cover_img = getattr(b, "cover_image", None) or "https://via.placeholder.com/55x75?text=Book"

            desc_raw = (getattr(b, "description", None) or "").strip()
            desc_html = (
                f'<div style="font-size:12px; color:#475569; margin-top:4px; line-height:1.45;">{desc_raw.replace("<", "&lt;").replace(">", "&gt;")}</div>'
                if desc_raw
                else ""
            )

            code_txt = str(getattr(b, "product_code", None) or "").strip()
            link_html = (
                f'<div style="margin-top:5px;"><a href="/item/{code_txt}" target="_blank" style="color:#2563eb; font-size:12px; font-weight:700; text-decoration:none;">🔗 Fungua Link (/item/{code_txt})</a></div>'
                if code_txt
                else '<div style="margin-top:5px;"><small style="color:#94a3b8;">Hakuna code/link bado</small></div>'
            )

            book_rows += f"""
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:10px;"><img src="{cover_img}" style="width:46px; height:64px; object-fit:cover; border-radius:5px; border:1px solid #cbd5e1;"></td>
                <td style="padding:10px;">
                    <strong>{str(getattr(b, "title", None) or "").replace("<", "&lt;")}</strong><br>
                    <small style="color:#64748b;">Code: {code_txt or "-"}</small>
                    {desc_html}
                    {link_html}
                </td>
                <td style="padding:10px; font-weight:700; color:#16a34a;">TZS {float(getattr(b, "price", 0) or 0):,.0f}</td>
                <td style="padding:10px; font-weight:700; color:{st_color};">{st_val}</td>
            </tr>
            """           
            desc_raw = (getattr(b, "description", None) or "").strip()
            desc_html = (
                f'<div style="font-size:12px; color:#475569; margin-top:4px; line-height:1.45;">{desc_raw.replace("<", "&lt;").replace(">", "&gt;")}</div>'
                if desc_raw
                else ""
            )
            code_txt = str(getattr(b, "product_code", None) or "").strip()
            link_html = (
                 f'<div style="margin-top:5px;">'
                 f'<a href="/item/{code_txt}" target="_blank" style="color:#2563eb; font-size:12px; font-weight:700; text-decoration:none;">🔗 Fungua Link (/item/{code_txt})</a>'
                 f'</div>'
                 if code_txt
                 else '<div style="margin-top:5px;"><small style="color:#94a3b8;">Hakuna code/link bado</small></div>'
            )

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Upload Kitabu — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {get_navbar(request)}
    <div style="max-width:860px; margin:28px auto; padding:0 15px;">
        {banner}
        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px;">
            <h2 style="margin:0 0 6px; color:#0f172a;">📚 Pakia Kitabu Kipya (eBook / PDF)</h2>
            <p style="margin:0 0 18px; color:#64748b; font-size:13px;">Jaza taarifa za kitabu, pakia jalada (Cover) na faili la kitabu (PDF) kisha tuma kwa ukaguzi.</p>

            <form action="/author/upload-book" method="POST" enctype="multipart/form-data" style="display:grid; gap:14px;">
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px;">
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Jina la Kitabu *</label>
                        <input type="text" name="title" placeholder="Mfano: The Untouchable Life" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                    </div>
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Bei ya Kitabu (TZS) *</label>
                        <input type="number" name="price" placeholder="Mfano: 5000" min="500" step="100" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                    </div>
                </div>

                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px;">
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Jalada la Kitabu (Cover Image) *</label>
                        <input type="file" name="cover_file" accept="image/*" required style="width:100%; padding:8px; background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                    </div>
                    <div>
                        <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Faili la Kitabu (PDF) *</label>
                        <input type="file" name="book_file" accept=".pdf,application/pdf" required style="width:100%; padding:8px; background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                    </div>
                </div>

                <div>
                    <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Maelezo Mafupi ya Kitabu</label>
                    <textarea name="description" rows="3" placeholder="Elezea ujumbe mkuu wa kitabu chako..." style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;"></textarea>
                </div>
                <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px; margin-bottom:10px;">
                     <input type="checkbox" id="acceptDriverEscrowTerms" name="accept_driver_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                     <label for="acceptDriverEscrowTerms" style="font-size:12.5px; color:#78350f; line-height:1.55; cursor:pointer;">
                         <strong>Sera ya Zero Custody &amp; Nauli ya Dereva (Terms &amp; Conditions):</strong> Ninakubali kuwa <strong>Gophigo</strong> inafuata sera ya <em>Zero Custody</em>, na kuwa fedha yoyote ya <strong>nauli ya usafiri</strong> inayopitia kwangu <strong>si mapato ya duka/mgahawa</strong> bali ni ya dereva/boda/msafirishaji. Ninaahidi kumlipa dereva/msafirishaji nauli yake mara tu <strong>Delivery PIN</strong> ya mteja inapothibitishwa, na nitawajibika kwa uzembe au ucheleweshaji wowote wa upande wangu.
                      </label>
                </div>
                <button type="submit" style="background:#16a34a; color:white; border:none; padding:13px; border-radius:9px; font-weight:800; font-size:15px; cursor:pointer;">
                    🚀 Pakia &amp; Wasilisha Kitabu
                </button>
            </form>
        </div>

        <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); overflow-x:auto;">
            <h3 style="margin:0 0 12px; color:#0f172a;">📖 Vitabu Vyako Ulivyopakia</h3>
            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                <thead>
                    <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                        <th style="padding:10px;">Jalada</th>
                        <th style="padding:10px;">Kitabu</th>
                        <th style="padding:10px;">Bei</th>
                        <th style="padding:10px;">Hali</th>
                    </tr>
                </thead>
                <tbody>
                    {book_rows or '<tr><td colspan="4" style="padding:16px; text-align:center; color:#64748b;">Bado hujapakia kitabu chochote.</td></tr>'}
                </tbody>
            </table>
        </div>
    </div>
    {FOOTER}
</body>
</html>"""


@app.post("/author/upload-book")
async def author_upload_book_submit(
    request: Request,
    title: str = Form(...),
    price: float = Form(...),
    description: str = Form(""),
    cover_file: UploadFile = File(...),
    book_file: UploadFile = File(...),
):
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/upload-book", status_code=303)

    clean_title = (title or "").strip()
    if not clean_title or float(price or 0) <= 0:
        return RedirectResponse(
            url=f"/author/upload-book?err={quote('Weka jina la kitabu na bei sahihi.')}",
            status_code=303,
        )

    if not cover_file or not cover_file.filename:
        return RedirectResponse(
            url=f"/author/upload-book?err={quote('Tafadhali chagua picha ya jalada la kitabu.')}",
            status_code=303,
        )

    if not book_file or not book_file.filename:
        return RedirectResponse(
            url=f"/author/upload-book?err={quote('Tafadhali chagua faili la PDF la kitabu.')}",
            status_code=303,
        )

    try:
        cover_up = cloudinary.uploader.upload(
            cover_file.file,
            folder="gophigo_book_covers",
            resource_type="image",
        )
        cover_url = cover_up.get("secure_url")

        pdf_up = cloudinary.uploader.upload(
            book_file.file,
            folder="gophigo_books",
            resource_type="raw",
        )
        pdf_url = pdf_up.get("secure_url")
    except Exception as up_err:
        return RedirectResponse(
            url=f"/author/upload-book?err={quote(f'Imeshindwa kupakia faili: {up_err}')}",
            status_code=303,
        )

    if not cover_url or not pdf_url:
        return RedirectResponse(
            url=f"/author/upload-book?err={quote('Upakiaji wa jalada au PDF haukukamilika. Jaribu tena.')}",
            status_code=303,
        )

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/upload-book", status_code=303)

        prod_code = f"BK-{uuid.uuid4().hex[:6].upper()}"
        new_book = Product(
            author_id=author.id,
            title=clean_title,
            category="Book",
            price=float(price),
            description=(description or "").strip() or None,
            cover_image=cover_url,
            file_url=pdf_url,
            product_code=prod_code,
            status="Pending Review",
        )
        session.add(new_book)
        session.commit()

    return RedirectResponse(
        url=f"/author/upload-book?msg={quote(f'Kitabu \"{clean_title}\" kimepakiwa na kutumwa kwa ukaguzi!')}",
        status_code=303,
    )

@app.post("/review/{purchase_id}")
def process_review(request: Request, purchase_id: int, rating: int = Form(...), comment: str = Form(...)):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login", status_code=303)
    with Session(engine) as session:
        p = session.get(Purchase, purchase_id)
        c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        if p and c:
            session.add(Review(author_id=p.author_id, customer_id=c.id, rating=rating, comment=comment))
            session.commit()
    return RedirectResponse(url="/my-library", status_code=303)


@app.get("/book/{book_id}")
def direct_book_link(request: Request, book_id: str):
    return RedirectResponse(url=f"/item/{book_id}", status_code=303)
    
@app.get("/item/{product_code}", response_class=HTMLResponse)
def direct_item_link(request: Request, product_code: str, ref: int = None):
    nav_html = get_navbar(request) if "get_navbar" in globals() and callable(get_navbar) else ""
    footer_html = globals().get("FOOTER", "")

    with Session(engine) as session:
        product = session.exec(select(Product).where(Product.product_code == product_code)).first()
        if not product:
            return HTMLResponse(content="<h1>Item not found</h1>", status_code=404)

        author = session.get(Author, product.author_id) if getattr(product, "author_id", None) else None
        raw_cover = (getattr(product, "cover_image", None) or "").strip()
        author_cover = (getattr(author, "cover_image", None) or "").strip() if author else ""
        chosen_cover = raw_cover or author_cover
        if chosen_cover and chosen_cover.startswith("/"):
            chosen_cover = f"{str(request.base_url).rstrip('/')}{chosen_cover}"
        cover_url = chosen_cover if chosen_cover.startswith("https://") else "https://via.placeholder.com/600x800?text=Gophigo+Book"
        raw_title = (getattr(product, "title", None) or "Gophigo Book").strip()
        title_text = raw_title.replace('"', "&quot;")
        author_text = (
            (getattr(product, "cast_or_artist", None) or "").strip()
            or ((getattr(author, "fullname", None) or "").strip() if author else "")
            or "Gophigo"
        ).replace('"', "&quot;")
        og_image_url = cover_url
        if "res.cloudinary.com" in cover_url and "/upload/" in cover_url:
            og_image_url = cover_url.replace(
                "/upload/",
                "/upload/w_1200,h_1200,c_pad,b_auto,q_auto,f_jpg/",
                1,
            )
        price_val = float(getattr(product, "price", None) or 0)
        price_label = f"TZS {price_val:,.0f}"
        desc_text = f"Bei: {price_label} — {author_text}"
        buy_url = f"/checkout-product/{product.id}"
        full_item_url = f"{str(request.base_url).rstrip('/')}/item/{product.product_code}"
        checkout_url = f"{str(request.base_url).rstrip('/')}/checkout-product/{product.id}"
        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title_text} — {price_label}</title>
    <meta property="og:url" content="{full_item_url}">
    <meta property="og:type" content="book">
    <meta property="og:site_name" content="Gophigo Store">
    <meta property="og:title" content="{title_text} — {price_label}">
    <meta property="og:description" content="{desc_text}">
    <meta property="og:image" content="{og_image_url}">
    <meta property="og:image:secure_url" content="{og_image_url}">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="1200">
    <meta property="og:image:alt" content="{title_text}">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{title_text} ({price_label})">
    <meta name="twitter:description" content="{desc_text}">
    <meta name="twitter:image" content="{og_image_url}">
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; margin:0; background:#f4f6f9; color:#2c3e50;">
    {nav_html}
    <div style="padding:36px 15px;">
        <div style="max-width:420px; margin:auto; background:white; border-radius:14px; padding:24px; text-align:center; box-shadow:0 6px 20px rgba(0,0,0,0.08);">
            <img src="{cover_url}" alt="{title_text}" style="width:190px; height:250px; object-fit:contain; background:#f8f9fa; border-radius:10px; margin:0 auto 14px; display:block;">
            <h2 style="margin:0 0 6px; font-size:20px; color:#1e293b;">{title_text}</h2>
            <p style="margin:0 0 10px; font-size:13.5px; color:#64748b;">{author_text}</p>
            <div style="font-size:22px; font-weight:700; color:#16a34a; margin:10px 0 18px;">{price_label}</div>
            <a href="{buy_url}" style="display:block; width:100%; box-sizing:border-box; background:#2ecc71; color:white; padding:14px; border-radius:9px; text-decoration:none; font-weight:700; font-size:16px;">
                Buy Now — {price_label}
            </a>
            <div style="margin-top:16px; padding-top:14px; border-top:1px solid #e2e8f0; text-align:left; font-size:12.5px;">
                <div style="font-weight:700; color:#334155; margin-bottom:5px;">🔗 Share / Item Link:</div>
                <div style="display:flex; gap:6px; align-items:center;">
                    <input id="itemShareLink" type="text" readonly value="{full_item_url}"
                           style="flex:1; padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px; background:#f8fafc; font-size:12px; color:#0f172a;">
                    <button type="button" onclick="copyItemLink()"
                            style="background:#0f172a; color:#facc15; border:none; padding:8px 12px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12px;">
                        Copy
                    </button>
                </div>
                <div style="margin-top:8px; font-size:11.5px; color:#64748b;">
                    Direct Checkout: <a href="/checkout-product/{product.id}" style="color:#2563eb; word-break:break-all;">{checkout_url}</a>
                </div>
            </div>
            <script>
            function copyItemLink() {{
                const inp = document.getElementById("itemShareLink");
                inp.select();
                inp.setSelectionRange(0, 99999);
                navigator.clipboard.writeText(inp.value).then(() => {{
                    alert("Link imenakiliwa: " + inp.value);
                }});
            }}
            </script>
        </div>
    </div>
    {footer_html}
</body>
</html>"""
        res = HTMLResponse(content=html, status_code=200)
        if ref:
            res.set_cookie(key="gophigo_ref", value=str(ref), max_age=86400 * 7, httponly=True, samesite="lax")
        return res
        
@app.post("/update-customer-avatar")
def update_customer_avatar(request: Request, avatar: UploadFile = File(...)):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url="/customer-login?next=/my-library", status_code=303)

    if avatar and avatar.filename:
        up = cloudinary.uploader.upload(avatar.file, folder="gophigo_avatars", resource_type="image")
        url = up.get("secure_url")
        if url:
            with Session(engine) as session:
                c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
                if c:
                    c.avatar_url = url
                    session.add(c)
                    session.commit()

    return RedirectResponse(url="/my-library", status_code=303)
@app.get("/.well-known/assetlinks.json")
def android_asset_links():
    sha256_fp = os.environ.get(
        "ANDROID_SHA256_FINGERPRINT",
        "REPLACE_WITH_YOUR_PLAY_CONSOLE_SHA256_FINGERPRINT",
    )
    return JSONResponse(
        content=[
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": "tz.co.gophigo.app",
                    "sha256_cert_fingerprints": [sha256_fp],
                },
            }
        ],
        media_type="application/json", 
    )
@app.get("/privacy", response_class=HTMLResponse)
def privacy_policy(request: Request):
    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Privacy Policy — Gophigo Store</title>
    </head>
    <body style="font-family: Poppins, Arial, sans-serif; background: #f4f6f9; margin: 0; color: #2c3e50;">
        {get_navbar(request)}
        <div style="max-width: 800px; margin: 30px auto; background: white; padding: 28px; border-radius: 12px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); line-height: 1.7;">
            <h1 style="margin-top: 0;">Privacy Policy — Gophigo Store</h1>
            <p><strong>Effective Date:</strong> December 2026</p>
            <p>Gophigo Store ("we", "our", or "us"), operated from P.O. Box 36282, Dar es Salaam, Tanzania (<code>www.gophigo.co.tz</code>), respects your privacy and protects your personal data.</p>
            <h3>1. Information We Collect</h3>
            <p>When you create an account, purchase digital content, book hotels, or buy bus tickets, we collect your name, email address, phone number (for mobile-money checkout and SMS ticket delivery), and optional profile avatar.</p>
            <h3>2. How We Use Information</h3>
            <p>We use your information strictly to process mobile-money payments, deliver purchased eBooks, newspapers, media, and tickets to your Gophigo Library, and settle creator/partner payouts.</p>
            <h3>3. Payments & Data Security</h3>
            <p>Mobile-money transactions are processed securely through licensed payment gateways (Snippe). We never store your mobile-money PIN. All traffic is encrypted via HTTPS.</p>
            <h3>4. Account & Data Deletion</h3>
            <p>You may request deletion of your account and personal data at any time by emailing <strong>support@gophigo.co.tz</strong> or contacting us via our platform.</p>
        </div>
        {FOOTER}
    </body>
    </html>
    """
def generate_plan_code() -> str:
    return f"LPP-{random.randint(1000, 9999)}"


def process_auto_rollovers(session: Session) -> int:
    """Inahamisha wateja ambao hawajamaliza 100% kabla ya cutoff_days kwenda cohort inayofuata."""
    today = date.today()
    moved = 0
    active_plans = session.exec(
        select(LipaPolepolePlan).where(LipaPolepolePlan.status == "active")
    ).all()

    for plan in active_plans:
        if plan.amount_paid >= plan.target_amount:
            plan.status = "completed"
            if not plan.ticket_code:
                plan.ticket_code = f"VIP-{random.randint(100000, 999999)}"
            session.add(plan)
            continue

        current_cohort = session.get(LipaPolepoleCohort, plan.cohort_id)
        if not current_cohort:
            continue

        days_left = (current_cohort.event_date - today).days
        if days_left <= current_cohort.cutoff_days:
            next_cohort = session.exec(
                select(LipaPolepoleCohort)
                .where(
                    LipaPolepoleCohort.event_id == plan.event_id,
                    LipaPolepoleCohort.event_date > current_cohort.event_date,
                    LipaPolepoleCohort.is_open == True,
                )
                .order_by(LipaPolepoleCohort.event_date.asc())
            ).first()

            if next_cohort:
                plan.cohort_id = next_cohort.id
                plan.rollover_count += 1
                plan.updated_at = datetime.now(timezone.utc)
                session.add(plan)
                moved += 1

    if moved > 0:
        session.commit()
    return moved

def _get_logged_gophigo_member(request: Request, session: Session) -> Optional[GophigoMemberAccount]:
    acc_cookie = (request.cookies.get("gph_member_acc") or "").strip().upper()
    if not acc_cookie:
        return None
    return session.exec(
        select(GophigoMemberAccount).where(GophigoMemberAccount.account_number == acc_cookie)
    ).first()

def _hash_member_password(raw_password: str) -> str:
    import hashlib
    salt = os.getenv("SECRET_KEY", "gophigo_member_salt_2026")
    return hashlib.sha256(f"{salt}:{raw_password.strip()}".encode("utf-8")).hexdigest()


@app.post("/lipapolepole/auth")
def lipapolepole_member_auth(
    mode: str = Form(...),  # signin | register
    account_or_phone: str = Form(""),
    password: str = Form(...),
    full_name: str = Form(""),
    account_type: str = Form("Male"),
    phone_number: str = Form(""),
    email: str = Form(""),
):
    from urllib.parse import quote

    clean_pwd = (password or "").strip()
    if len(clean_pwd) < 4:
        return RedirectResponse(
            f"/lipapolepole?err={quote('Password lazima iwe na angalau herufi au tarakimu 4.')}",
            status_code=303,
        )
    pwd_hashed = _hash_member_password(clean_pwd)

    with Session(engine) as session:
        if mode == "signin":
            q_raw = (account_or_phone or "").strip()
            q_upper = q_raw.upper()
            q_lower = q_raw.lower()
            norm_q = _normalize_tz_phone(q_raw)

            member = session.exec(
                select(GophigoMemberAccount).where(GophigoMemberAccount.account_number == q_upper)
            ).first()
            if not member and norm_q:
                member = session.exec(
                    select(GophigoMemberAccount).where(GophigoMemberAccount.phone_number == norm_q)
                ).first()
            if not member and "@" in q_lower:
                member = session.exec(
                    select(GophigoMemberAccount).where(GophigoMemberAccount.email == q_lower)
                ).first()

            if not member:
                return RedirectResponse(
                    f"/lipapolepole?err={quote('Akaunti haijapatikana. Hakikisha namba yako ya GPH-XXXX, simu, au email, au jisajili upya.')}",
                    status_code=303,
                )

            # Ikiwa akaunti ilifunguliwa awali kabla ya mfumo wa password, ihifadhi password hii mpya
            if not member.password_hash:
                member.password_hash = pwd_hashed
                session.add(member)
                session.commit()
            elif member.password_hash != pwd_hashed:
                return RedirectResponse(
                    f"/lipapolepole?err={quote('Password uliyoingiza si sahihi. Tafadhali jaribu tena.')}",
                    status_code=303,
                )

            welcome_msg = f"Karibu tena {member.full_name} ({member.account_number})!"
            resp = RedirectResponse(f"/lipapolepole?msg={quote(welcome_msg)}", status_code=303)
            resp.set_cookie(key="gph_member_acc", value=member.account_number, max_age=60 * 60 * 24 * 30, httponly=True)
            return resp

        else:
            clean_type = (account_type or "Male").strip().capitalize()
            if clean_type not in ("Male", "Female", "Company"):
                clean_type = "Male"
            norm_phone = _normalize_tz_phone(phone_number)
            clean_email = (email or "").strip().lower() or None

            existing = session.exec(
                select(GophigoMemberAccount).where(
                    GophigoMemberAccount.phone_number == norm_phone,
                    GophigoMemberAccount.account_type == clean_type,
                )
            ).first()
            if existing:
                return RedirectResponse(
                    f"/lipapolepole?err={quote(f'Namba hii tayari imesajiliwa na akaunti {existing.account_number}. Tumia sehemu ya Sign In upande wa kushoto.')}",
                    status_code=303,
                )

            last_m = session.exec(
                select(GophigoMemberAccount).order_by(GophigoMemberAccount.id.desc())
            ).first()
            next_num = 1001 + (last_m.id if last_m and last_m.id else 0)
            new_acc_code = f"GPH-{next_num}"

            member = GophigoMemberAccount(
                account_number=new_acc_code,
                full_name=full_name.strip(),
                account_type=clean_type,
                phone_number=norm_phone,
                email=clean_email,
                password_hash=pwd_hashed,
            )
            session.add(member)
            session.commit()
            session.refresh(member)

            reg_msg = f"Hongera {member.full_name}! Akaunti yako imetengenezwa: {member.account_number}. Itumie kuingia wakati mwingine."
            resp = RedirectResponse(f"/lipapolepole?msg={quote(reg_msg)}", status_code=303)
            resp.set_cookie(key="gph_member_acc", value=member.account_number, max_age=60 * 60 * 24 * 30, httponly=True)
            return resp

@app.get("/lipapolepole/logout")
def lipapolepole_member_logout():
    resp = RedirectResponse("/lipapolepole", status_code=303)
    resp.delete_cookie("gph_member_acc")
    return resp

@app.get("/lipapolepole", response_class=HTMLResponse)
def lipapolepole_catalog_page(request: Request, msg: str = "", err: str = ""):
    with Session(engine) as session:
        member = _get_logged_gophigo_member(request, session)

        alert_html = ""
        if msg:
            alert_html = f'<div style="background:#dcfce7; border:1px solid #86efac; color:#166534; padding:14px 18px; border-radius:12px; margin-bottom:20px; font-weight:700;">✅ {msg}</div>'
        elif err:
            alert_html = f'<div style="background:#fee2e2; border:1px solid #fca5a5; color:#991b1b; padding:14px 18px; border-radius:12px; margin-bottom:20px; font-weight:700;">⚠️ {err}</div>'

        if not member:
            return f"""
            <html>
            <head>
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>GOPHIGO — Sign In or Register</title>
            </head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
                {get_navbar(request)}
                <div style="max-width:920px; margin:30px auto; padding:0 16px;">
                    {alert_html}
                    <div style="background:linear-gradient(135deg, #0f172a, #1e293b); color:white; padding:26px; border-radius:18px; margin-bottom:22px; text-align:center;">
                        <h1 style="margin:0 0 8px; font-size:26px;">Karibu <span style="color:#4ade80;">GOPHIGO</span></h1>
                        <p style="margin:0; color:#cbd5e1; font-size:14.5px;">Ingia kwenye akaunti yako au fungua akaunti mpya (<strong>GPH-XXXX</strong>) ili kuona matukio na kufanya malipo kwa usalama.</p>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:18px; align-items:start;">
                        <div style="background:white; padding:24px; border-radius:16px; border:2px solid #16a34a; box-shadow:0 8px 22px rgba(0,0,0,0.05);">
                            <span style="background:#dcfce7; color:#166534; padding:4px 12px; border-radius:999px; font-size:11.5px; font-weight:800;">ALREADY A CUSTOMER?</span>
                            <h2 style="margin:10px 0 6px; font-size:20px;">🔑 Sign In</h2>
                            <p style="margin:0 0 14px; font-size:13px; color:#64748b;">Ingiza <strong>Namba ya Akaunti (GPH-XXXX)</strong>, <strong>Namba ya Simu</strong>, au <strong>Email</strong> kisha weka <strong>Password</strong> yako.</p>
                            <form method="post" action="/lipapolepole/auth" style="display:grid; gap:12px;">
                                <input type="hidden" name="mode" value="signin">
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Account Number (GPH-XXXX) / Phone / Email</label>
                                    <input type="text" name="account_or_phone" placeholder="Mfano: GPH-1001 au 0712345678" required style="width:100%; padding:11px; border:1px solid #cbd5e1; border-radius:10px; font-size:14px; font-weight:700; box-sizing:border-box;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Password</label>
                                    <input type="password" name="password" placeholder="Ingiza Password yako" required style="width:100%; padding:11px; border:1px solid #cbd5e1; border-radius:10px; font-size:14px; box-sizing:border-box;">
                                </div>
                                <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px; margin-bottom:10px;">
                                      <input type="checkbox" id="acceptDriverEscrowTerms" name="accept_driver_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                                      <label for="acceptDriverEscrowTerms" style="font-size:12.5px; color:#78350f; line-height:1.55; cursor:pointer;">
                                           <strong>Sera ya Zero Custody &amp; Nauli ya Dereva (Terms &amp; Conditions):</strong> Ninakubali kuwa <strong>Gophigo</strong> inafuata sera ya <em>Zero Custody</em>, na kuwa fedha yoyote ya <strong>nauli ya usafiri</strong> inayopitia kwangu <strong>si mapato ya duka/mgahawa</strong> bali ni ya dereva/boda/msafirishaji. Ninaahidi kumlipa dereva/msafirishaji nauli yake mara tu <strong>Delivery PIN</strong> ya mteja inapothibitishwa, na nitawajibika kwa uzembe au ucheleweshaji wowote wa upande wangu.
                                      </label>
                                 </div>
                                <button type="submit" style="background:#16a34a; color:white; border:none; padding:13px; border-radius:10px; font-weight:800; font-size:15px; cursor:pointer;">🔓 Sign In &amp; Tazama Matukio</button>
                            </form>
                        </div>

                        <div style="background:white; padding:24px; border-radius:16px; border:1px solid #cbd5e1; box-shadow:0 8px 22px rgba(0,0,0,0.05);">
                            <span style="background:#fef3c7; color:#92400e; padding:4px 12px; border-radius:999px; font-size:11.5px; font-weight:800;">NEW CUSTOMER?</span>
                            <h2 style="margin:10px 0 6px; font-size:20px;">🆕 Register Account</h2>
                            <p style="margin:0 0 14px; font-size:13px; color:#64748b;">Jaza taarifa zako upate namba yako ya kudumu ya <strong>GPH-XXXX</strong> papo hapo.</p>
                            <form method="post" action="/lipapolepole/auth" style="display:grid; gap:10px;">
                                <input type="hidden" name="mode" value="register">
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Full Name / Company Name</label>
                                    <input type="text" name="full_name" placeholder="Mfano: Mwikwabe Gotora" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:10px; font-size:14px; box-sizing:border-box;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Sex / Account Type</label>
                                    <select name="account_type" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:10px; background:white; font-weight:700; font-size:13.5px; box-sizing:border-box;">
                                        <option value="Male">Male (Mwanaume)</option>
                                        <option value="Female">Female (Mwanamke)</option>
                                        <option value="Company">Company / Institution (Kampuni)</option>
                                    </select>
                                </div>
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Phone Number</label>
                                    <input type="tel" name="phone_number" placeholder="07..." required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:10px; font-size:14px; box-sizing:border-box;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Email Address (Hiari / Optional)</label>
                                    <input type="email" name="email" placeholder="mfano@email.com" style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:10px; font-size:14px; box-sizing:border-box;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:12px; font-weight:700; margin-bottom:4px;">Create Password</label>
                                    <input type="password" name="password" placeholder="Weka Password (angalau herufi 4)" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:10px; font-size:14px; box-sizing:border-box;">
                                </div>
                                <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px; margin-bottom:10px;">
                                      <input type="checkbox" id="acceptDriverEscrowTerms" name="accept_driver_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                                      <label for="acceptDriverEscrowTerms" style="font-size:12.5px; color:#78350f; line-height:1.55; cursor:pointer;">
                                           <strong>Sera ya Zero Custody &amp; Nauli ya Dereva (Terms &amp; Conditions):</strong> Ninakubali kuwa <strong>Gophigo</strong> inafuata sera ya <em>Zero Custody</em>, na kuwa fedha yoyote ya <strong>nauli ya usafiri</strong> inayopitia kwangu <strong>si mapato ya duka/mgahawa</strong> bali ni ya dereva/boda/msafirishaji. Ninaahidi kumlipa dereva/msafirishaji nauli yake mara tu <strong>Delivery PIN</strong> ya mteja inapothibitishwa, na nitawajibika kwa uzembe au ucheleweshaji wowote wa upande wangu.
                                      </label>
                                 </div>
                                <button type="submit" style="background:#0f172a; color:#facc15; border:none; padding:13px; border-radius:10px; font-weight:800; font-size:15px; cursor:pointer;">🚀 Register &amp; Pata GPH-XXXX</button>
                            </form>
                        </div>
                    </div>
                </div>
                {FOOTER}
            </body>
            </html>
            """

        events = session.exec(
            select(LipaPolepoleEvent)
            .where(LipaPolepoleEvent.is_active == True)
            .order_by(LipaPolepoleEvent.id.asc())
        ).all()
        all_cohorts = session.exec(select(LipaPolepoleCohort)).all()

        cards_html = ""
        events_payload = {}
        for idx, ev in enumerate(events, start=1):
            cat_lower = (ev.category or "").lower()
            is_football = any(w in cat_lower for w in ("football", "soccer", "mpira", "derby", "sport", "match", "ligi"))
            action_btn_label = "⚽ Lipia Tukio" if is_football else "💳 Lipa Polepole"
            action_btn_bg = "#16a34a" if is_football else "#0f172a"

            cover = ev.cover_image or "https://images.unsplash.com/photo-1540575467063-178a50c2df87?auto=format&fit=crop&w=900&q=80"
            ev_cohorts = [c.cohort_name for c in all_cohorts if c.event_id == ev.id]
            seasons_list = ev_cohorts if ev_cohorts else ["Msimu wa 1"]
            min_dep_amount = round(float(ev.total_price or 0) * (float(ev.min_deposit_pct or 20.0) / 100.0), 0)
            if min_dep_amount <= 0:
                min_dep_amount = float(ev.min_installment or 10000.0)
            ref_preview = f"GPH-{ev.id}-{member.account_number.replace('GPH-', '')}-{uuid.uuid4().hex[:4].upper()}"

            events_payload[str(ev.id)] = {
                "id": ev.id,
                "num": idx,
                "title": ev.title,
                "category": ev.category,
                "location": ev.location,
                "description": ev.description or "Chagua njia ya malipo hapa chini kukamilisha malipo yako.",
                "total_price": ev.total_price,
                "min_deposit": min_dep_amount,
                "is_football": is_football,
                "btn_label": action_btn_label,
                "seasons": seasons_list,
                "ref_number": ref_preview,
            }

            cards_html += f"""
            <div style="background:white; border-radius:16px; overflow:hidden; box-shadow:0 6px 20px rgba(15,23,42,0.06); border:1px solid #e2e8f0; display:flex; flex-direction:column;">
                <div style="position:relative; height:195px;">
                    <img src="{cover}" style="width:100%; height:100%; object-fit:cover; display:block;">
                    <span style="position:absolute; top:12px; left:12px; background:rgba(15,23,42,0.88); color:#facc15; padding:4px 12px; border-radius:999px; font-size:11.5px; font-weight:800;">
                        #{idx} • {ev.category.upper()}
                    </span>
                    <span style="position:absolute; bottom:10px; left:12px; background:rgba(0,0,0,0.75); color:white; padding:4px 10px; border-radius:8px; font-size:11.5px; font-weight:600;">
                        📍 {ev.location}
                    </span>
                </div>
                <div style="padding:18px; flex:1; display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <h3 style="margin:0 0 6px; font-size:18px; color:#0f172a;">{idx}. {ev.title}</h3>
                        <p style="margin:0 0 14px; font-size:13px; color:#64748b; line-height:1.5;">{ev.description or ''}</p>
                    </div>
                    <div>
                        <div style="display:flex; justify-content:space-between; background:#f8fafc; padding:10px 12px; border-radius:10px; margin-bottom:12px; border:1px solid #e2e8f0;">
                            <div>
                                <small style="display:block; font-size:10.5px; color:#64748b; font-weight:700;">BEI KAMILI</small>
                                <strong style="font-size:14.5px; color:#0f172a;">TZS {ev.total_price:,.0f}</strong>
                            </div>
                            <div style="text-align:right;">
                                <small style="display:block; font-size:10.5px; color:#64748b; font-weight:700;">KIANZIO CHA CHINI</small>
                                <strong style="font-size:14.5px; color:#16a34a;">TZS {min_dep_amount:,.0f}</strong>
                            </div>
                        </div>
                        <button type="button" onclick="openPayModal('{ev.id}')" style="width:100%; background:{action_btn_bg}; color:white; border:none; padding:12px; border-radius:10px; font-weight:800; font-size:14.5px; cursor:pointer;">
                            {action_btn_label}
                        </button>
                    </div>
                </div>
            </div>
            """

        events_json = json.dumps(events_payload)

    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>GOPHIGO — Orodha ya Matukio &amp; Malipo</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
        {get_navbar(request)}
        <div style="max-width:1100px; margin:24px auto; padding:0 16px;">
            {alert_html}

            <div style="background:white; border:2px solid #16a34a; border-radius:14px; padding:14px 18px; margin-bottom:22px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <div>
                    <span style="background:#dcfce7; color:#166534; padding:3px 10px; border-radius:999px; font-size:11px; font-weight:800;">🆔 UMEINGIA KWENYE MFUMO</span>
                    <strong style="display:block; font-size:16.5px; margin-top:4px;">{member.full_name} • Akaunti: <span style="color:#16a34a;">{member.account_number}</span></strong>
                    <small style="color:#64748b;">Simu iliyosajiliwa: {member.phone_number}</small>
                </div>
                <a href="/lipapolepole/logout" style="background:#f1f5f9; color:#334155; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:12.5px; font-weight:700;">Toka / Badili Akaunti</a>
            </div>

            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(290px, 1fr)); gap:20px;">
                {cards_html}
            </div>
        </div>

        <div id="payModal" style="display:none; position:fixed; inset:0; background:rgba(15,23,42,0.75); z-index:9999; align-items:center; justify-content:center; padding:14px;">
            <div style="background:white; width:100%; max-width:480px; border-radius:20px; overflow:hidden; box-shadow:0 20px 45px rgba(0,0,0,0.35); max-height:92vh; overflow-y:auto;">
                <div style="background:#0f172a; color:white; padding:18px 20px; display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <small id="mCategory" style="color:#facc15; font-weight:800; font-size:11px; text-transform:uppercase;"></small>
                        <h3 id="mTitle" style="margin:3px 0 0; font-size:19px;"></h3>
                    </div>
                    <button type="button" onclick="closePayModal()" style="background:rgba(255,255,255,0.12); color:white; border:none; width:34px; height:34px; border-radius:999px; font-size:18px; cursor:pointer;">✕</button>
                </div>

                <div style="padding:20px;">
                    <div style="background:#f0fdf4; border:1px solid #86efac; padding:12px 14px; border-radius:12px; margin-bottom:16px; font-size:13px;">
                        <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
                            <span style="color:#166534;">Mteja / Akaunti:</span>
                            <strong>{member.full_name} ({member.account_number})</strong>
                        </div>
                        <div style="display:flex; justify-content:space-between;">
                            <span style="color:#166534;">Your Reference Number:</span>
                            <strong id="mRefText" style="color:#0f172a; font-family:monospace; font-size:13.5px;"></strong>
                        </div>
                    </div>

                    <label style="display:block; font-size:12.5px; font-weight:800; color:#334155; margin-bottom:8px;">Chagua Njia ya Malipo:</label>
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:16px;">
                        <button type="button" id="tabMobileBtn" onclick="switchPayTab('mobile')" style="padding:11px; border-radius:10px; border:2px solid #16a34a; background:#dcfce7; color:#166534; font-weight:800; cursor:pointer; font-size:13.5px;">
                            📲 Lipa Kwa Simu
                        </button>
                        <button type="button" id="tabBankBtn" onclick="switchPayTab('bank')" style="padding:11px; border-radius:10px; border:2px solid #cbd5e1; background:white; color:#475569; font-weight:800; cursor:pointer; font-size:13.5px;">
                            🏦 Lipa Kwa Benki
                        </button>
                    </div>

                    <form id="mobilePayForm" method="post" action="/lipapolepole/pay" style="display:grid; gap:12px;">
                        <input type="hidden" name="event_id" id="mobEventId">
                        <input type="hidden" name="payment_method" value="Mobile">
                        <input type="hidden" name="payment_ref" id="mobRefInput">
                        <input type="hidden" name="season_label" id="mobSeasonInput">

                        <div>
                            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                                <label style="font-size:12.5px; font-weight:700;">Namba ya Simu ya Kulipia (M-Pesa / Mixx / Airtel)</label>
                                <button type="button" onclick="var inp=document.getElementById('mobPhoneInput'); inp.value=''; inp.focus();" style="background:#e2e8f0; border:none; padding:3px 9px; border-radius:6px; font-size:11px; font-weight:700; color:#0f172a; cursor:pointer;">✏️ Badili Namba</button>
                            </div>
                            <input type="tel" id="mobPhoneInput" name="phone_number" value="{member.phone_number}" placeholder="Weka namba ya simu ya kulipia..." required style="width:100%; padding:11px; border:1px solid #cbd5e1; border-radius:10px; font-size:14.5px; font-weight:700; box-sizing:border-box;">
                            <small style="color:#64748b; font-size:11px;">Unaweza kutumia namba hii au kuandika namba nyingine yoyote — malipo yataingia kwenye akaunti yako <strong>{member.account_number}</strong>.</small>
                        </div>

                        <div>
                            <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Kiasi Unacholipa Sasa — Amount (TZS)</label>
                            <input type="number" name="amount_paid" id="mobAmountInput" min="1000" step="1000" required style="width:100%; padding:12px; border:2px solid #16a34a; border-radius:10px; font-size:16px; font-weight:900; box-sizing:border-box;">
                        </div>
                        <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px; margin-bottom:10px;">
                                <input type="checkbox" id="acceptDriverEscrowTerms" name="accept_driver_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                                 <label for="acceptDriverEscrowTerms" style="font-size:12.5px; color:#78350f; line-height:1.55; cursor:pointer;">
                                        <strong>Sera ya Zero Custody &amp; Nauli ya Dereva (Terms &amp; Conditions):</strong> Ninakubali kuwa <strong>Gophigo</strong> inafuata sera ya <em>Zero Custody</em>, na kuwa fedha yoyote ya <strong>nauli ya usafiri</strong> inayopitia kwangu <strong>si mapato ya duka/mgahawa</strong> bali ni ya dereva/boda/msafirishaji. Ninaahidi kumlipa dereva/msafirishaji nauli yake mara tu <strong>Delivery PIN</strong> ya mteja inapothibitishwa, na nitawajibika kwa uzembe au ucheleweshaji wowote wa upande wangu.
                                  </label>
                        </div>
                        <button type="submit" id="mobSubmitBtn" style="background:#16a34a; color:white; border:none; padding:13px; border-radius:10px; font-weight:900; font-size:15px; cursor:pointer;">
                            📲 Tuma Malipo Kwa Simu
                        </button>
                    </form>

                    <form id="bankPayForm" method="post" action="/lipapolepole/pay" enctype="multipart/form-data" style="display:none; gap:12px;">
                        <input type="hidden" name="event_id" id="bnkEventId">
                        <input type="hidden" name="payment_method" value="Bank">
                        <input type="hidden" name="payment_ref" id="bnkRefInput">
                        <input type="hidden" name="season_label" id="bnkSeasonInput">
                        <input type="hidden" name="phone_number" value="{member.phone_number}">

                        <div style="background:#f8fafc; border:1px solid #cbd5e1; padding:11px; border-radius:10px; font-size:12.5px; line-height:1.5;">
                            <strong>Maelekezo ya Benki (CRDB / NMB / NBC):</strong><br>
                            Jina la Akaunti: <strong>GOPHIGO GROUP LTD</strong><br>
                            CRDB: <strong>0150000000000</strong> • NMB: <strong>20100000000</strong><br>
                            Tumia Reference: <strong id="bnkRefHelper" style="color:#16a34a;"></strong>
                        </div>

                        <div>
                            <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Kiasi Ulicholipia Benki — Amount (TZS)</label>
                            <input type="number" name="amount_paid" id="bnkAmountInput" min="1000" step="1000" required style="width:100%; padding:12px; border:2px solid #0f172a; border-radius:10px; font-size:16px; font-weight:900; box-sizing:border-box;">
                        </div>

                        <div>
                            <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Pakia Risiti ya Benki (Bank Slip / Screenshot)</label>
                            <input type="file" name="bank_receipt" accept="image/*,.pdf" required style="width:100%; font-size:13px;">
                        </div>
                         <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px; margin-bottom:10px;">
                                      <input type="checkbox" id="acceptDriverEscrowTerms" name="accept_driver_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                                      <label for="acceptDriverEscrowTerms" style="font-size:12.5px; color:#78350f; line-height:1.55; cursor:pointer;">
                                           <strong>Sera ya Zero Custody &amp; Nauli ya Dereva (Terms &amp; Conditions):</strong> Ninakubali kuwa <strong>Gophigo</strong> inafuata sera ya <em>Zero Custody</em>, na kuwa fedha yoyote ya <strong>nauli ya usafiri</strong> inayopitia kwangu <strong>si mapato ya duka/mgahawa</strong> bali ni ya dereva/boda/msafirishaji. Ninaahidi kumlipa dereva/msafirishaji nauli yake mara tu <strong>Delivery PIN</strong> ya mteja inapothibitishwa, na nitawajibika kwa uzembe au ucheleweshaji wowote wa upande wangu.
                                      </label>
                          </div>
                          <button type="submit" style="background:#0f172a; color:#facc15; border:none; padding:13px; border-radius:10px; font-weight:900; font-size:15px; cursor:pointer;">
                            🏦 Thibitisha Malipo ya Benki
                        </button>
                    </form>
                </div>
            </div>
        </div>

        <script>
        const EVENTS_DATA = {events_json};

        function openPayModal(evId) {{
            const ev = EVENTS_DATA[String(evId)];
            if (!ev) return;

            document.getElementById('mCategory').textContent = 'TUKIO #' + ev.num + ' • ' + ev.category + ' (' + ev.location + ')';
            document.getElementById('mTitle').textContent = ev.num + '. ' + ev.title;
            document.getElementById('mRefText').textContent = ev.ref_number;
            document.getElementById('bnkRefHelper').textContent = ev.ref_number;

            document.getElementById('mobEventId').value = ev.id;
            document.getElementById('bnkEventId').value = ev.id;
            document.getElementById('mobRefInput').value = ev.ref_number;
            document.getElementById('bnkRefInput').value = ev.ref_number;

            const defSeason = (ev.seasons && ev.seasons.length > 0) ? ev.seasons[0] : 'Msimu wa 1';
            document.getElementById('mobSeasonInput').value = defSeason;
            document.getElementById('bnkSeasonInput').value = defSeason;

            document.getElementById('mobAmountInput').value = Math.round(ev.min_deposit);
            document.getElementById('bnkAmountInput').value = Math.round(ev.min_deposit);
            document.getElementById('mobSubmitBtn').textContent = ev.btn_label + ' (Kwa Simu)';

            switchPayTab('mobile');
            document.getElementById('payModal').style.display = 'flex';
        }}

        function closePayModal() {{
            document.getElementById('payModal').style.display = 'none';
        }}

        function switchPayTab(tab) {{
            const mobForm = document.getElementById('mobilePayForm');
            const bnkForm = document.getElementById('bankPayForm');
            const mobBtn = document.getElementById('tabMobileBtn');
            const bnkBtn = document.getElementById('tabBankBtn');

            if (tab === 'mobile') {{
                mobForm.style.display = 'grid';
                bnkForm.style.display = 'none';
                mobBtn.style.borderColor = '#16a34a';
                mobBtn.style.background = '#dcfce7';
                mobBtn.style.color = '#166534';
                bnkBtn.style.borderColor = '#cbd5e1';
                bnkBtn.style.background = 'white';
                bnkBtn.style.color = '#475569';
            }} else {{
                mobForm.style.display = 'none';
                bnkForm.style.display = 'grid';
                bnkBtn.style.borderColor = '#0f172a';
                bnkBtn.style.background = '#0f172a';
                bnkBtn.style.color = '#facc15';
                mobBtn.style.borderColor = '#cbd5e1';
                mobBtn.style.background = 'white';
                mobBtn.style.color = '#475569';
            }}
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/lipapolepole/pay")
def lipapolepole_submit_payment(
    request: Request,
    event_id: int = Form(...),
    payment_method: str = Form("Mobile"),
    payment_ref: str = Form(...),
    season_label: str = Form("Msimu wa 1"),
    phone_number: str = Form(...),
    amount_paid: float = Form(...),
    bank_receipt: Optional[UploadFile] = File(None),
):
    from urllib.parse import quote
    import httpx

    with Session(engine) as session:
        member = _get_logged_gophigo_member(request, session)
        if not member:
            return RedirectResponse(f"/lipapolepole?err={quote('Tafadhali ingia kwenye akaunti yako kwanza.')}", status_code=303)

        ev = session.get(LipaPolepoleEvent, event_id)
        if not ev:
            return RedirectResponse(f"/lipapole?err={quote('Tukio halikupatikana.')}", status_code=303)

        amt = float(amount_paid)
        gophigo_cut = round(amt * 0.05, 2)
        partner_cut = round(amt - gophigo_cut, 2)
        norm_phone = _normalize_tz_phone(phone_number)

        receipt_url = None
        if payment_method == "Bank" and bank_receipt and bank_receipt.filename:
            up = cloudinary.uploader.upload(bank_receipt.file, folder="gophigo_lipapolepole_bank", resource_type="auto")
            receipt_url = up.get("secure_url")

        inst = LipaPolepoleInstallment(
            event_id=ev.id,
            account_number=member.account_number,
            customer_name=member.full_name,
            phone_number=norm_phone,
            season_label=season_label,
            payment_method=payment_method,
            payment_ref=payment_ref.strip(),
            bank_receipt_url=receipt_url,
            amount_paid=amt,
            partner_share=partner_cut,
            gophigo_fee=gophigo_cut,
            status="Pending-Bank" if payment_method == "Bank" else "Pending",
        )
        session.add(inst)
        session.commit()

        # Kama ni malipo ya Simu, tuma Snippe USSD Push moja kwa moja
        if payment_method == "Mobile":
            snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
            if snippe_key:
                try:
                    payload = {
                        "payment_type": "mobile",
                        "details": {"amount": int(amt), "currency": "TZS"},
                        "phone_number": norm_phone,
                        "customer": {
                            "firstname": member.full_name.split()[0],
                            "lastname": member.full_name.split()[-1],
                            "email": f"{member.account_number.lower()}@gophigo.co.tz",
                        },
                        "metadata": {"payment_ref": payment_ref.strip(), "account_number": member.account_number},
                    }
                    httpx.post(
                        "https://api.snippe.sh/v1/payments",
                        json=payload,
                        headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                        timeout=15.0,
                    )
                except Exception as e:
                    print("Snippe LipaPolepole push error:", e)

            ok = f"Ombi la malipo la TZS {amt:,.0f} (Ref: {payment_ref}) limetumwa kwenye simu {phone_number}. Weka PIN kukamilisha!"
        else:
            ok = f"Risiti yako ya benki ya TZS {amt:,.0f} (Ref: {payment_ref}) imepokelewa kwenye akaunti {member.account_number}!"

    return RedirectResponse(f"/lipapolepole?msg={quote(ok)}", status_code=303)
    
@app.get("/author/lipapolepole", response_class=HTMLResponse)
def author_lipapolepole_page(request: Request, submitted: int = 0):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/lipapolepole", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/lipapolepole", status_code=303)

        my_events = session.exec(
            select(LipaPolepoleEvent)
            .where(LipaPolepoleEvent.organizer_id == author.id)
            .order_by(LipaPolepoleEvent.id.desc())
        ).all()
        cohorts = session.exec(select(LipaPolepoleCohort)).all()
        plans = session.exec(select(LipaPolepolePlan)).all()

        success_banner = ""
        if submitted == 1:
            success_banner = """
            <div style="background:#dcfce7; border:1px solid #86efac; color:#166534; padding:14px 18px; border-radius:10px; margin-bottom:20px; font-weight:600;">
                ✅ Tukio lako limepokelewa! Timu ya GOPHIGO italihakiki na kuliweka hewani hivi punde ili wateja waanze kulipa polepole.
            </div>
            """

        rows = ""
        for ev in my_events:
            ev_cohorts = ", ".join(
                f"{c.cohort_name} ({c.event_date})" for c in cohorts if c.event_id == ev.id
            )
            ev_plans = [p for p in plans if p.event_id == ev.id]
            collected = sum(p.amount_paid for p in ev_plans)
            partner_earnings = collected * 0.95
            status_badge = (
                '<span style="background:#dcfce7; color:#166534; padding:4px 10px; border-radius:999px; font-size:11.5px; font-weight:700;">✅ Hewani (Approved)</span>'
                if ev.is_active
                else '<span style="background:#fef3c7; color:#92400e; padding:4px 10px; border-radius:999px; font-size:11.5px; font-weight:700;">⏳ Inasubiri Uhakiki</span>'
            )
            thumb = ev.cover_image or "https://via.placeholder.com/75x50?text=Event"
            rows += f"""
            <tr style="border-bottom:1px solid #eee;">
                <td style="padding:10px;"><img src="{thumb}" style="width:72px; height:48px; object-fit:cover; border-radius:6px;"></td>
                <td style="padding:10px;"><strong>{ev.title}</strong><br><small style="color:#64748b;">{ev.category} • {ev.location}</small></td>
                <td style="padding:10px;">TZS {ev.total_price:,.0f}<br><small style="color:#16a34a;">Kianzio: {ev.min_deposit_pct:.0f}%</small></td>
                <td style="padding:10px;"><small>{ev_cohorts or 'Hakuna msimu'}</small></td>
                <td style="padding:10px;">{status_badge}</td>
                <td style="padding:10px;">Wateja: {len(ev_plans)}<br><strong style="color:#16a34a;">TZS {partner_earnings:,.0f}</strong><br><small style="color:#64748b;">(95% Mgao Wako)</small></td>
             </tr>
             """

    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Matukio Makubwa (LipaPolepole) - GOPHIGO Partner</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
        {get_navbar(request)}
        <div style="max-width:960px; margin:25px auto; padding:0 15px;">
            {success_banner}
            <div style="background:white; padding:26px; border-radius:16px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px;">
                <span style="background:#fef3c7; color:#92400e; padding:4px 12px; border-radius:999px; font-size:12px; font-weight:800;">🎯 PARTNER EVENT LAUNCHPAD</span>
                <h2 style="margin:10px 0 6px;">Weka Tukio Kubwa Kwenye LipaPolepole</h2>
                <p style="margin:0 0 18px; color:#64748b; font-size:14px;">
                    Chagua aina ya tukio lako, pakia picha yenye mvuto, na weka gharama. Tukishahakiki, litaingia hewani moja kwa moja na utapokea <strong>95% ya kila malipo ya mteja</strong>.
                </p>

                <form method="post" action="/author/lipapolepole/create" enctype="multipart/form-data" style="display:grid; gap:14px;">
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:5px;">1. Chagua Aina ya Tukio Kubwa</label>
                            <select name="category" required style="width:100%; padding:11px; border:1px solid #cbd5e1; border-radius:9px; background:white; font-size:14px;">
                                <option value="Cruise">🛳️ Cruise / Yacht Party</option>
                                <option value="Vacation">🏝️ Vacation / Safari / Tour</option>
                                <option value="Concert">🎤 Tamasha Kubwa / Festival</option>
                                <option value="Football">⚽ Mechi Kubwa / Sports &amp; Marathon</option>
                            </select>
                        </div>
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:5px;">2. Jina la Tukio</label>
                            <input type="text" name="title" placeholder="Mfano: Kilimanjaro Marathon VIP Package" required style="width:100%; padding:11px; border:1px solid #cbd5e1; border-radius:9px; font-size:14px; box-sizing:border-box;">
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:5px;">3. Eneo / Mkoa wa Tukio</label>
                            <input type="text" name="location" placeholder="Mfano: Moshi, Kilimanjaro / Zanzibar" required style="width:100%; padding:11px; border:1px solid #cbd5e1; border-radius:9px; font-size:14px; box-sizing:border-box;">
                        </div>
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:5px;">4. Pakia Picha ya Tangazo (Cover)</label>
                            <input type="file" name="cover_file" accept="image/*" required style="width:100%; padding:9px; border:1px solid #cbd5e1; border-radius:9px; background:#f8fafc; font-size:13px; box-sizing:border-box;">
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:12px; background:#f8fafc; padding:14px; border-radius:12px; border:1px solid #e2e8f0;">
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Gharama Kamili (TZS)</label>
                            <input type="number" name="total_price" placeholder="Mfano: 350000" min="5000" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                        </div>
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Kianzio cha Kwanza (%)</label>
                            <input type="number" name="min_deposit_pct" value="20" min="5" max="100" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                        </div>
                        <div>
                            <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Kiwango cha Chini cha Awamu (TZS)</label>
                            <input type="number" name="min_installment" value="10000" min="1000" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:8px; box-sizing:border-box;">
                        </div>
                    </div>

                    <div>
                        <label style="display:block; font-weight:700; font-size:13px; margin-bottom:4px;">Maelezo ya Kifurushi (Kinachojumuishwa)</label>
                        <textarea name="description" rows="2" placeholder="Elezea huduma, usafiri, malazi, au zawadi zilizopo kwenye kifurushi hiki..." required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:9px; box-sizing:border-box;"></textarea>
                    </div>

                    <h4 style="margin:4px 0 0;">📅 Tarehe ya Tukio &amp; Misimu ya Auto-Rollover (Weka angalau tarehe 1)</h4>
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                        <div><label><small><strong>Tarehe Kuu / Msimu 1:</strong></small></label><input type="date" name="date_1" required style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;"></div>
                        <div><label><small><strong>Msimu 2 (Hiari):</strong></small></label><input type="date" name="date_2" style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;"></div>
                        <div><label><small><strong>Msimu 3 (Hiari):</strong></small></label><input type="date" name="date_3" style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;"></div>
                        <div><label><small><strong>Msimu 4 (Hiari):</strong></small></label><input type="date" name="date_4" style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;"></div>
                    </div>

                    <button type="submit" style="background:linear-gradient(135deg, #16a34a, #15803d); color:white; border:none; padding:13px; border-radius:10px; font-weight:800; font-size:15px; cursor:pointer;">
                        🚀 Wasilisha Tukio Kwa Uhakiki
                    </button>
                </form>
            </div>

            <div style="background:white; padding:22px; border-radius:16px; box-shadow:0 4px 16px rgba(15,23,42,0.06); overflow-x:auto;">
                <h3 style="margin-top:0;">Matukio Yako ya LipaPolepole</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                    <thead>
                        <tr style="background:#f8fafc;">
                            <th style="padding:10px;">Picha</th>
                            <th style="padding:10px;">Tukio</th>
                            <th style="padding:10px;">Gharama</th>
                            <th style="padding:10px;">Misimu</th>
                            <th style="padding:10px;">Hali</th>
                            <th style="padding:10px;">Mapato Yako</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="6" style="padding:18px; text-align:center; color:#64748b;">Bado hujawasilisha tukio lolote la LipaPolepole.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/author/lipapolepole/create")
def author_lipapolepole_create(
    request: Request,
    title: str = Form(...),
    category: str = Form("Cruise"),
    location: str = Form(...),
    total_price: float = Form(...),
    min_deposit_pct: float = Form(20.0),
    min_installment: float = Form(10000.0),
    cover_file: UploadFile = File(...),
    description: str = Form(""),
    date_1: str = Form(""),
    date_2: str = Form(""),
    date_3: str = Form(""),
    date_4: str = Form(""),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/lipapolepole", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        final_cover_url = None
        if cover_file and cover_file.filename:
            up = cloudinary.uploader.upload(
                cover_file.file,
                folder="gophigo_lipapolepole",
                resource_type="image",
            )
            final_cover_url = up.get("secure_url") 

        ev = LipaPolepoleEvent(
            organizer_id=author.id,
            title=title.strip(),
            category=category,
            location=location.strip(),
            total_price=float(total_price),
            min_deposit_pct=float(min_deposit_pct),
            min_installment=float(min_installment),
            cover_image=final_cover_url,
            description=description.strip() or None,
            is_active=False,  # Inasubiri Admin a-approve kabla ya kwenda hewani
        )
        session.add(ev)
        session.commit()
        session.refresh(ev)

        seasons = [
            ("Msimu wa 1", date_1, 1),
            ("Msimu wa 2", date_2, 2),
            ("Msimu wa 3", date_3, 3),
            ("Msimu wa 4", date_4, 4),
        ]
        for label, d_str, seq in seasons:
            if not d_str or not d_str.strip():
                continue
            parsed_d = None
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
                try:
                    parsed_d = datetime.strptime(d_str.strip(), fmt).date()
                    break
                except ValueError:
                    continue
            if parsed_d:
                session.add(
                    LipaPolepoleCohort(
                        event_id=ev.id,
                        cohort_name=f"{label} ({parsed_d.strftime('%b %Y')})",
                        event_date=parsed_d,
                        sequence_order=seq,
                    )
                )
        session.commit()       
    return RedirectResponse("/author/lipapolepole?submitted=1", status_code=303)
def _normalize_tz_phone(raw_phone: str) -> str:
    digits = "".join(ch for ch in (raw_phone or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        return "255" + digits[1:]
    if digits.startswith("255") and len(digits) == 12:
        return digits
    if len(digits) == 9:
        return "255" + digits
    return digits


def _vip_award_label(account_type: str) -> str:
    t = (account_type or "Male").strip().lower()
    if t == "female":
        return "👸 Queen of the Match"
    if t == "company":
        return "🏆 Champion of the Match"
    return "👑 King of the Match"


def _apply_paid_vip_payment(session: Session, pay: VipBidPayment) -> None:
    if pay.status == "Paid":
        return
    pay.status = "Paid"
    session.add(pay)

    acc_no = pay.account_number.strip().upper()
    existing_total = session.exec(
        select(VipBidderTotal).where(
            VipBidderTotal.auction_id == pay.auction_id,
            VipBidderTotal.account_number == acc_no,
        )
    ).first()

    if existing_total:
        existing_total.total_paid = round(float(existing_total.total_paid or 0.0) + float(pay.amount), 2)
        existing_total.bidder_name = pay.bidder_name
        existing_total.bidder_type = pay.bidder_type
        if pay.media_code:
            existing_total.media_code = pay.media_code
        existing_total.updated_at = datetime.now(timezone.utc)
        session.add(existing_total)
    else:
        session.add(
            VipBidderTotal(
                auction_id=pay.auction_id,
                account_number=acc_no,
                bidder_type=pay.bidder_type,
                bidder_name=pay.bidder_name,
                total_paid=float(pay.amount),
                media_code=pay.media_code,
            )
        )


def build_service_sales_report(
    session: Session,
    author_id: int,
    service_filter: str = "All",
    period: str = "month",
) -> dict:
    now_dt = datetime.now(timezone.utc)
    today_str = now_dt.strftime("%Y-%m-%d")
    month_prefix = now_dt.strftime("%Y-%m")
    year_prefix = now_dt.strftime("%Y")

    clean_period = (period or "month").strip().lower()
    if clean_period not in ("day", "month", "year"):
        clean_period = "month"

    purchases = session.exec(
        select(Purchase).where(Purchase.author_id == author_id)
    ).all()

    paid_statuses = {"paid", "completed", "success", "succeeded", "partially_paid", "deposit_paid"}

    def _rec_dt(rec) -> Optional[datetime]:
        for attr in ("created_at", "paid_at", "updated_at"):
            val = getattr(rec, attr, None)
            if isinstance(val, datetime):
                return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
        return None

    def _matches_service(rec) -> bool:
        if not service_filter or service_filter.strip().lower() == "all":
            return True
        fmt = (getattr(rec, "format_bought", None) or "").strip().lower()
        target = service_filter.strip().lower()
        if target in ("book", "author"):
            return fmt in ("book", "ebook", "pdf", "media", "audio", "video", "newspaper", "manual", "law", "")
        return fmt == target

    today_total = 0.0
    month_total = 0.0
    year_total = 0.0
    period_gross = 0.0
    period_partner = 0.0
    period_fee = 0.0
    period_count = 0
    item_counts: dict[str, int] = {}
    item_revenue: dict[str, float] = {}

    for p in purchases:
        st = (getattr(p, "status", None) or "").strip().lower()
        if st not in paid_statuses:
            continue
        if not _matches_service(p):
            continue

        dt = _rec_dt(p)
        amt = float(getattr(p, "amount_paid", None) or 0.0)
        partner_amt = float(getattr(p, "partner_share", None) or round(amt * 0.90, 2))
        fee_amt = float(getattr(p, "gophigo_fee", None) or round(amt * 0.10, 2))
        title_key = (getattr(p, "book_title", None) or getattr(p, "format_bought", None) or "Item").strip()

        in_day = bool(dt and dt.strftime("%Y-%m-%d") == today_str)
        in_month = bool(dt and dt.strftime("%Y-%m") == month_prefix)
        in_year = bool(dt and dt.strftime("%Y") == year_prefix)

        if in_day:
            today_total += amt
        if in_month:
            month_total += amt
        if in_year:
            year_total += amt

        in_selected = (
            (clean_period == "day" and in_day)
            or (clean_period == "year" and in_year)
            or (clean_period == "month" and in_month)
        )
        if in_selected:
            period_gross += amt
            period_partner += partner_amt
            period_fee += fee_amt
            period_count += 1
            item_counts[title_key] = item_counts.get(title_key, 0) + 1
            item_revenue[title_key] = item_revenue.get(title_key, 0.0) + amt

    if (service_filter or "All").strip().lower() in ("all", "lipapolepole"):
        my_events = session.exec(
            select(LipaPolepoleEvent).where(LipaPolepoleEvent.organizer_id == author_id)
        ).all()
        ev_map = {e.id: e.title for e in my_events if e.id is not None}
        if ev_map:
            installments = session.exec(
                select(LipaPolepoleInstallment).where(
                    LipaPolepoleInstallment.event_id.in_(list(ev_map.keys())),
                    LipaPolepoleInstallment.status == "paid",
                )
            ).all()
            for inst in installments:
                dt = _rec_dt(inst)
                amt = float(getattr(inst, "amount_paid", None) or getattr(inst, "amount", None) or 0.0)
                p_share = float(
                    getattr(inst, "partner_share", None)
                    or getattr(inst, "organizer_share", None)
                    or round(amt * 0.95, 2)
                )
                g_fee = float(getattr(inst, "gophigo_fee", None) or round(amt * 0.05, 2))
                ev_title = ev_map.get(inst.event_id, "LipaPolepole Event")

                in_day = bool(dt and dt.strftime("%Y-%m-%d") == today_str)
                in_month = bool(dt and dt.strftime("%Y-%m") == month_prefix)
                in_year = bool(dt and dt.strftime("%Y") == year_prefix)

                if in_day:
                    today_total += amt
                if in_month:
                    month_total += amt
                if in_year:
                    year_total += amt

                in_selected = (
                    (clean_period == "day" and in_day)
                    or (clean_period == "year" and in_year)
                    or (clean_period == "month" and in_month)
                )
                if in_selected:
                    period_gross += amt
                    period_partner += p_share
                    period_fee += g_fee
                    period_count += 1
                    item_counts[ev_title] = item_counts.get(ev_title, 0) + 1
                    item_revenue[ev_title] = item_revenue.get(ev_title, 0.0) + amt

    fast_moving = sorted(
        [
            {"name": k, "units": item_counts[k], "revenue": item_revenue[k]}
            for k in item_counts
        ],
        key=lambda x: (-x["units"], -x["revenue"]),
    )[:5]

    return {
        "period": clean_period,
        "today_total": today_total,
        "month_total": month_total,
        "year_total": year_total,
        "period_gross": period_gross,
        "period_partner": period_partner,
        "period_fee": period_fee,
        "period_count": period_count,
        "fast_moving": fast_moving,
    }


def render_sales_report_block(
    report: dict,
    base_url: str,
    title: str = "📊 Ripoti ya Mauzo & Bidhaa Zinazotoka Haraka",
    low_stock_items: Optional[list[dict]] = None,
    slow_moving_names: Optional[list[str]] = None,
) -> str:
    cur_period = report.get("period") or "month"
    sep = "&" if "?" in base_url else "?"

    def _p_btn(key: str, label: str) -> str:
        active = cur_period == key
        bg = "#16a34a" if active else "#f1f5f9"
        fg = "white" if active else "#334155"
        return (
            f'<a href="{base_url}{sep}period={key}" '
            f'style="background:{bg}; color:{fg}; padding:6px 12px; border-radius:7px; '
            f'text-decoration:none; font-size:12px; font-weight:700;">{label}</a>'
        )

    period_label = {"day": "Leo (Siku)", "month": "Mwezi Huu", "year": "Mwaka Huu"}.get(cur_period, "Mwezi Huu")

    fast_list = report.get("fast_moving") or []
    if fast_list:
        fm_rows = "".join(
            f'<tr style="border-bottom:1px solid #f1f5f9;">'
            f'<td style="padding:8px; font-weight:700; color:#0f172a;">{(x.get("name") or "").replace("<", "&lt;")}</td>'
            f'<td style="padding:8px; text-align:center;"><strong>{int(x.get("units") or 0)}</strong></td>'
            f'<td style="padding:8px; text-align:right; font-weight:700; color:#16a34a;">TZS {float(x.get("revenue") or 0):,.0f}</td>'
            f'</tr>'
            for x in fast_list
        )
    else:
        fm_rows = '<tr><td colspan="3" style="padding:12px; text-align:center; color:#64748b; font-size:12.5px;">Hakuna mauzo yaliyorekodiwa katika kipindi hiki bado.</td></tr>'

    extra_panels = ""
    if low_stock_items is not None:
        if low_stock_items:
            ls_html = "".join(
                f'<div style="display:flex; justify-content:space-between; padding:6px 0; border-bottom:1px solid #fee2e2; font-size:12.5px;">'
                f'<span>{(it.get("name") or "").replace("<", "&lt;")} <small style="color:#64748b;">({(it.get("shop") or "").replace("<", "&lt;")})</small></span>'
                f'<strong style="color:#dc2626;">Stock: {int(it.get("stock") or 0)}</strong>'
                f'</div>'
                for it in low_stock_items[:6]
            )
        else:
            ls_html = '<div style="font-size:12.5px; color:#166534;">✅ Hakuna bidhaa iliyo chini ya stock ya tahadhari (≤ 5).</div>'

        slow_list = slow_moving_names or []
        sm_html = (
            ", ".join(n.replace("<", "&lt;") for n in slow_list[:6])
            if slow_list
            else "Bidhaa zote zina mzunguko au hazina mauzo bado."
        )

        extra_panels = f"""
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(260px, 1fr)); gap:12px; margin-top:14px;">
            <div style="background:#fef2f2; border:1px solid #fecaca; border-radius:10px; padding:12px;">
                <div style="font-size:12px; font-weight:800; color:#991b1b; margin-bottom:6px;">⚠️ Low Stock Alert (Stock ≤ 5)</div>
                {ls_html}
            </div>
            <div style="background:#fffbeb; border:1px solid #fde68a; border-radius:10px; padding:12px;">
                <div style="font-size:12px; font-weight:800; color:#92400e; margin-bottom:6px;">🐢 Bidhaa Zinazotoka Taratibu (Slow-Moving)</div>
                <div style="font-size:12.5px; color:#78350f; line-height:1.5;">{sm_html}</div>
            </div>
        </div>
        """

    return f"""
    <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px; border-top:4px solid #0f172a;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px;">
            <div>
                <h3 style="margin:0; color:#0f172a;">{title}</h3>
                <small style="color:#64748b;">Kipindi kilichochaguliwa: <strong>{period_label}</strong> • Miamala: <strong>{int(report.get("period_count") or 0)}</strong></small>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
                {_p_btn("day", "📅 Siku")}
                {_p_btn("month", "🗓️ Mwezi")}
                {_p_btn("year", "📆 Mwaka")}
            </div>
        </div>

        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:10px; margin-bottom:16px;">
            <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:12px;">
                <div style="font-size:11px; font-weight:700; color:#64748b;">MAUZO YA LEO</div>
                <div style="font-size:17px; font-weight:900; color:#0f172a; margin-top:2px;">TZS {float(report.get("today_total") or 0):,.0f}</div>
            </div>
            <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:12px;">
                <div style="font-size:11px; font-weight:700; color:#64748b;">MAUZO YA MWEZI</div>
                <div style="font-size:17px; font-weight:900; color:#0f172a; margin-top:2px;">TZS {float(report.get("month_total") or 0):,.0f}</div>
            </div>
            <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:12px;">
                <div style="font-size:11px; font-weight:700; color:#64748b;">MAUZO YA MWAKA</div>
                <div style="font-size:17px; font-weight:900; color:#0f172a; margin-top:2px;">TZS {float(report.get("year_total") or 0):,.0f}</div>
            </div>
            <div style="background:#f0fdf4; border:1px solid #86efac; border-radius:10px; padding:12px;">
                <div style="font-size:11px; font-weight:800; color:#166534;">MGAO WAKO ({period_label.upper()})</div>
                <div style="font-size:17px; font-weight:900; color:#15803d; margin-top:2px;">TZS {float(report.get("period_partner") or 0):,.0f}</div>
            </div>
        </div>

        <h4 style="margin:0 0 8px; font-size:13px; color:#0f172a;">🔥 Fast-Moving Items / Huduma Zinazotoka Haraka ({period_label})</h4>
        <div style="overflow-x:auto;">
            <table style="width:100%; border-collapse:collapse; font-size:13px; border:1px solid #e2e8f0;">
                <thead>
                    <tr style="background:#f8fafc; text-align:left;">
                        <th style="padding:8px;">Bidhaa / Huduma</th>
                        <th style="padding:8px; text-align:center;">Idadi ya Oda</th>
                        <th style="padding:8px; text-align:right;">Jumla ya Mauzo</th>
                    </tr>
                </thead>
                <tbody>{fm_rows}</tbody>
            </table>
        </div>

        {extra_panels}
    </div>
    """

@app.post("/vip-bidding/register-account")
def register_gophigo_member_account(
    full_name: str = Form(...),
    account_type: str = Form("Male"),
    phone_number: str = Form(...),
    email: str = Form(""),
):
    from urllib.parse import quote

    clean_type = account_type.strip().capitalize()
    if clean_type not in ("Male", "Female", "Company"):
        clean_type = "Male"
    norm_phone = _normalize_tz_phone(phone_number)

    with Session(engine) as session:
        # Kama namba ya simu tayari ina akaunti ya aina hiyohiyo, irudishe badala ya kurudia
        existing = session.exec(
            select(GophigoMemberAccount).where(
                GophigoMemberAccount.phone_number == norm_phone,
                GophigoMemberAccount.account_type == clean_type,
            )
        ).first()
        if existing:
            msg = f"Akaunti yako tayari ipo! Namba yako ni {existing.account_number} ({existing.full_name})."
            return RedirectResponse(f"/vip-bidding?acc={existing.account_number}&msg={quote(msg)}", status_code=303)

        last_member = session.exec(
            select(GophigoMemberAccount).order_by(GophigoMemberAccount.id.desc())
        ).first()
        next_num = 1001 + (last_member.id if last_member and last_member.id else 0)
        acc_code = f"GPH-{next_num}"

        member = GophigoMemberAccount(
            account_number=acc_code,
            full_name=full_name.strip(),
            account_type=clean_type,
            phone_number=norm_phone,
            email=email.strip() or None,
        )
        session.add(member)
        session.commit()

    ok = f"Hongera {full_name.strip()}! Namba yako ya Akaunti ya GOPHIGO ni {acc_code}. Itumie kulipa kwa Simu au Benki muda wowote!"
    return RedirectResponse(f"/vip-bidding?acc={acc_code}&msg={quote(ok)}", status_code=303)


@app.get("/vip-bidding", response_class=HTMLResponse)
def vip_bidding_page(request: Request, acc: str = "", msg: str = "", err: str = "", ref: str = ""):
    now_utc = datetime.now(timezone.utc)
    clean_acc = (acc or "").strip().upper()

    with Session(engine) as session:
        member = None
        if clean_acc:
            member = session.exec(
                select(GophigoMemberAccount).where(GophigoMemberAccount.account_number == clean_acc)
            ).first()
            if not member:
                norm_q = _normalize_tz_phone(clean_acc)
                member = session.exec(
                    select(GophigoMemberAccount).where(GophigoMemberAccount.phone_number == norm_q)
                ).first()
                if member:
                    clean_acc = member.account_number

        auctions = session.exec(
            select(VipAuctionItem)
            .where(VipAuctionItem.is_active == True)
            .order_by(VipAuctionItem.id.desc())
        ).all()
        totals = session.exec(
            select(VipBidderTotal).order_by(VipBidderTotal.total_paid.desc(), VipBidderTotal.updated_at.asc())
        ).all()

        alert_html = ""
        if msg:
            verify_btn = (
                f' <a href="/vip-bidding/verify/{ref}?acc={clean_acc}" style="background:#0f172a; color:#facc15; padding:5px 12px; border-radius:6px; text-decoration:none; margin-left:8px; font-size:12.5px;">🔄 Hakiki Malipo Yangu</a>'
                if ref
                else ""
            )
            alert_html = f'<div style="background:#dcfce7; border:1px solid #86efac; color:#166534; padding:14px 18px; border-radius:12px; margin-bottom:20px; font-weight:700;">✅ {msg}{verify_btn}</div>'
        elif err:
            alert_html = f'<div style="background:#fee2e2; border:1px solid #fca5a5; color:#991b1b; padding:14px 18px; border-radius:12px; margin-bottom:20px; font-weight:700;">⚠️ {err}</div>'

        # Kadi ya Utambulisho wa Akaunti (GPH-XXXX)
        if member:
            account_banner = f"""
            <div style="background:white; border:2px solid #f59e0b; border-radius:16px; padding:18px 20px; margin-bottom:24px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; box-shadow:0 6px 20px rgba(245,158,11,0.12);">
                <div>
                    <span style="background:#fef3c7; color:#92400e; padding:3px 10px; border-radius:999px; font-size:11.5px; font-weight:800;">🆔 AKAUNTI INAYOTUMIKA SASA</span>
                    <h3 style="margin:6px 0 2px; font-size:20px; color:#0f172a;">{member.full_name} — <span style="color:#d97706;">{member.account_number}</span></h3>
                    <small style="color:#475569;">Taji Linaloshindaniwa: <strong>{_vip_award_label(member.account_type)}</strong> • Simu: {member.phone_number}</small>
                </div>
                <a href="/vip-bidding" style="background:#f1f5f9; color:#334155; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:12.5px; font-weight:700;">Badili Akaunti</a>
            </div>
            """
        else:
            account_banner = """
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(290px, 1fr)); gap:16px; margin-bottom:26px;">
                <div style="background:white; border-radius:16px; padding:20px; border:1px solid #e2e8f0; box-shadow:0 4px 15px rgba(0,0,0,0.04);">
                    <h3 style="margin:0 0 6px; font-size:17px;">🆕 1. Fungua Akaunti ya GOPHIGO (Bure)</h3>
                    <p style="margin:0 0 12px; font-size:13px; color:#64748b;">Pata namba yako ya kudumu (mfano <strong>GPH-1001</strong>) ili malipo ya Simu na Benki yote yajumlishwe pamoja.</p>
                    <form method="post" action="/vip-bidding/register-account" style="display:grid; gap:9px;">
                        <input type="text" name="full_name" placeholder="Jina Kamili au Jina la Kampuni" required style="padding:10px; border:1px solid #cbd5e1; border-radius:8px; font-size:13.5px;">
                        <select name="account_type" required style="padding:10px; border:1px solid #cbd5e1; border-radius:8px; background:white; font-weight:700; font-size:13.5px;">
                            <option value="Male">👑 Mwanaume (King of the Match)</option>
                            <option value="Female">👸 Mwanamke (Queen of the Match)</option>
                            <option value="Company">🏆 Kampuni / Taasisi (Champion of the Match)</option>
                        </select>
                        <input type="tel" name="phone_number" placeholder="Namba ya Simu (07...)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:8px; font-size:13.5px;">
                        <button type="submit" style="background:#0f172a; color:#facc15; border:none; padding:11px; border-radius:8px; font-weight:800; cursor:pointer;">🆔 Pata Namba Yangu ya Akaunti</button>
                    </form>
                </div>

                <div style="background:white; border-radius:16px; padding:20px; border:1px solid #e2e8f0; box-shadow:0 4px 15px rgba(0,0,0,0.04);">
                    <h3 style="margin:0 0 6px; font-size:17px;">🔑 2. Tayari Una Akaunti ya GOPHIGO?</h3>
                    <p style="margin:0 0 12px; font-size:13px; color:#64748b;">Ingiza namba yako ya akaunti (<strong>GPH-XXXX</strong>) au namba ya simu ili kuona dau lako na kuongeza dau.</p>
                    <form method="get" action="/vip-bidding" style="display:grid; gap:10px;">
                        <input type="text" name="acc" placeholder="Mfano: GPH-1001 au 0712..." required style="padding:11px; border:2px solid #f59e0b; border-radius:8px; font-size:14px; font-weight:700;">
                        <button type="submit" style="background:#f59e0b; color:#0f172a; border:none; padding:11px; border-radius:8px; font-weight:900; cursor:pointer;">🔓 Fungua Akaunti Yangu</button>
                    </form>
                </div>
            </div>
            """

        cards_html = ""
        for item in auctions:
            item_totals = [t for t in totals if t.auction_id == item.id and (t.total_paid or 0) > 0]
            male_list = [t for t in item_totals if (t.bidder_type or "").lower() == "male"]
            female_list = [t for t in item_totals if (t.bidder_type or "").lower() == "female"]
            comp_list = [t for t in item_totals if (t.bidder_type or "").lower() == "company"]

            king_top = male_list[0] if male_list else None
            queen_top = female_list[0] if female_list else None
            champ_top = comp_list[0] if comp_list else None

            my_total_obj = next((t for t in item_totals if member and t.account_number == member.account_number), None)
            my_current_paid = my_total_obj.total_paid if my_total_obj else 0.0

            ends_iso = ""
            is_closed = False
            if item.ends_at:
                end_dt = item.ends_at if item.ends_at.tzinfo else item.ends_at.replace(tzinfo=timezone.utc)
                ends_iso = end_dt.isoformat()
                if now_utc >= end_dt:
                    is_closed = True

            cover = item.cover_image or "https://images.unsplash.com/photo-1514525253161-7a46d19cd819?auto=format&fit=crop&w=900&q=80"

            def _leader_card(badge_title: str, top_obj, bg: str, border: str):
                if top_obj:
                    target_amt = top_obj.total_paid + item.min_increment
                    status_tag = "Mshindi Rasmi" if is_closed else f"Linalofuata: TZS {target_amt:,.0f}"
                    return f"""
                    <div style="background:{bg}; border:1px solid {border}; padding:13px; border-radius:12px;">
                        <small style="display:block; font-weight:800; font-size:11px; color:#78350f; text-transform:uppercase;">{badge_title}</small>
                        <strong style="display:block; font-size:15.5px; color:#0f172a; margin:4px 0;">{top_obj.bidder_name} <small style="color:#64748b;">({top_obj.account_number})</small></strong>
                        <span style="font-size:16px; font-weight:900; color:#15803d;">TZS {top_obj.total_paid:,.0f}</span>
                        <small style="display:block; color:#475569; font-size:11px; margin-top:3px;">{status_tag}</small>
                    </div>
                    """
                return f"""
                <div style="background:#f8fafc; border:1px dashed #cbd5e1; padding:13px; border-radius:12px;">
                    <small style="display:block; font-weight:800; font-size:11px; color:#475569; text-transform:uppercase;">{badge_title}</small>
                    <strong style="display:block; font-size:14px; color:#64748b; margin:4px 0;">Bado Hakuna Dau</strong>
                    <span style="font-size:13.5px; font-weight:700; color:#0f172a;">Anza na TZS {item.starting_price:,.0f}</span>
                </div>
                """

            crowns_html = (
                _leader_card("👑 King of the Match (Wanaume)", king_top, "#fefce8", "#fde047")
                + _leader_card("👸 Queen of the Match (Wanawake)", queen_top, "#fdf2f8", "#f9a8d4")
                + _leader_card("🏆 Champion of the Match (Makampuni)", champ_top, "#eff6ff", "#93c5fd")
            )

            board_rows = ""
            for t in item_totals[:15]:
                board_rows += f"""
                <tr style="border-bottom:1px solid #f1f5f9;">
                    <td style="padding:8px 10px; font-weight:800; font-size:12px;">{_vip_award_label(t.bidder_type)}</td>
                    <td style="padding:8px 10px; font-weight:700;">{t.bidder_name} <small style="color:#64748b;">({t.account_number})</small></td>
                    <td style="padding:8px 10px; text-align:right; font-weight:900; color:#16a34a;">TZS {t.total_paid:,.0f}</td>
                </tr>
                """
            if not board_rows:
                board_rows = "<tr><td colspan='3' style='padding:12px; text-align:center; color:#64748b; font-size:13px;'>Malipo ya kwanza yakithibitishwa, jina na namba ya akaunti vitaonekana hapa papo hapo!</td></tr>"

            timer_badge = (
                '<span style="background:#dc2626; color:white; padding:5px 12px; border-radius:999px; font-size:12px; font-weight:800;">🔒 MNADA UMEFUNGWA</span>'
                if is_closed
                else f'<span class="vip-countdown" data-ends="{ends_iso}" style="background:#0f172a; color:#4ade80; padding:5px 12px; border-radius:999px; font-size:12px; font-weight:800;">⏳ Inapakia muda...</span>'
            )

            if is_closed:
                action_area = '<div style="background:#fee2e2; color:#991b1b; padding:14px; border-radius:12px; text-align:center; font-weight:700;">Muda wa ushindani wa mechi hii umefungwa rasmi. Washindi wanaandaliwa kwa itifaki ya VVIP!</div>'
            elif not member:
                action_area = '<div style="background:#fef3c7; border:1px solid #f59e0b; color:#92400e; padding:14px; border-radius:12px; text-align:center; font-weight:700;">👆 Tafadhali fungua au ingiza namba yako ya Akaunti ya GOPHIGO (<strong>GPH-XXXX</strong>) hapo juu ili uweke au uongeze dau kwa Simu au Benki.</div>'
            else:
                my_status_note = (
                    f"Dau lako lililokusanywa kwenye mechi hii ni <strong>TZS {my_current_paid:,.0f}</strong>. Kiasi unacholipa sasa kitajumlishwa juu yake!"
                    if my_current_paid > 0
                    else "Bado hujaweka dau kwenye mechi hii. Anza dau lako la kwanza sasa!"
                )
                action_area = f"""
                <div style="background:#f8fafc; padding:16px; border-radius:12px; border:1px solid #e2e8f0;">
                    <div style="background:#e0f2fe; color:#0c4a6e; padding:10px 12px; border-radius:8px; font-size:13px; margin-bottom:12px;">
                        🆔 Akaunti: <strong>{member.account_number}</strong> ({member.full_name}) • {my_status_note}
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:14px;">
                        <form method="post" action="/vip-bidding/pay-mobile" style="background:white; padding:14px; border-radius:10px; border:1px solid #cbd5e1; display:grid; gap:9px;">
                            <h4 style="margin:0; font-size:14px; color:#0f172a;">📲 Lipa Kwa Simu (Snippe Instant Push)</h4>
                            <input type="hidden" name="auction_id" value="{item.id}">
                            <input type="hidden" name="account_number" value="{member.account_number}">
                            <input type="tel" name="pay_phone" value="{member.phone_number}" placeholder="Namba ya Simu ya Kulipia" required style="padding:9px; border:1px solid #cbd5e1; border-radius:7px; font-size:13px;">
                            <input type="text" name="media_code" placeholder="Kodi ya Mwandishi / Media (Hiari)" style="padding:9px; border:1px solid #cbd5e1; border-radius:7px; font-size:13px;">
                            <input type="number" name="amount" value="{int(item.starting_price)}" min="1000" step="1000" required style="padding:10px; border:2px solid #f59e0b; border-radius:7px; font-size:15px; font-weight:800;">
                            <button type="submit" style="background:#f59e0b; color:#0f172a; border:none; padding:11px; border-radius:8px; font-weight:900; cursor:pointer;">⚡ Lipa Kwa Simu Sasa</button>
                        </form>

                        <form method="post" action="/vip-bidding/pay-bank" enctype="multipart/form-data" style="background:white; padding:14px; border-radius:10px; border:1px solid #cbd5e1; display:grid; gap:9px;">
                            <h4 style="margin:0; font-size:14px; color:#0f172a;">🏦 Lipa Kwa Benki (CRDB / NMB / NBC)</h4>
                            <div style="background:#f1f5f9; padding:8px; border-radius:6px; font-size:11.5px; color:#334155;">
                                Weka Kumbukumbu (Ref): <strong>{member.account_number}</strong><br>
                                CRDB: <strong>0150000000000</strong> • NMB: <strong>20100000000</strong> (GOPHIGO GROUP LTD)
                            </div>
                            <input type="hidden" name="auction_id" value="{item.id}">
                            <input type="hidden" name="account_number" value="{member.account_number}">
                            <input type="number" name="amount" placeholder="Kiasi Ulicholipia Benki (TZS)" min="1000" required style="padding:9px; border:1px solid #cbd5e1; border-radius:7px; font-size:13.5px; font-weight:700;">
                            <input type="text" name="media_code" placeholder="Kodi ya Mwandishi / Media (Hiari)" style="padding:9px; border:1px solid #cbd5e1; border-radius:7px; font-size:13px;">
                            <div>
                                <small style="display:block; color:#64748b; margin-bottom:2px;">Pakia Picha/Risiti ya Benki:</small>
                                <input type="file" name="bank_receipt" accept="image/*,.pdf" required style="font-size:12px; width:100%;">
                            </div>
                            <button type="submit" style="background:#0f172a; color:#facc15; border:none; padding:11px; border-radius:8px; font-weight:800; cursor:pointer;">🏦 Wasilisha Muamala wa Benki</button>
                        </form>
                    </div>
                </div>
                """

            cards_html += f"""
            <div style="background:white; border-radius:18px; overflow:hidden; box-shadow:0 8px 25px rgba(15,23,42,0.08); border:1px solid #e2e8f0; margin-bottom:28px;">
                <div style="position:relative; height:225px;">
                    <img src="{cover}" style="width:100%; height:100%; object-fit:cover; display:block;">
                    <div style="position:absolute; inset:0; background:linear-gradient(to top, rgba(15,23,42,0.9), rgba(15,23,42,0.15));"></div>
                    <div style="position:absolute; top:14px; left:14px; right:14px; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px;">
                        <span style="background:#facc15; color:#0f172a; padding:5px 14px; border-radius:999px; font-size:12px; font-weight:900;">
                            🏆 {item.category.upper()} • 📍 {item.location}
                        </span>
                        {timer_badge}
                    </div>
                    <div style="position:absolute; bottom:16px; left:18px; right:18px; color:white;">
                        <h2 style="margin:0 0 4px; font-size:23px;">{item.title}</h2>
                        <p style="margin:0; font-size:13.5px; color:#e2e8f0;">{item.description or 'Shindana kutwaa taji la King, Queen, au Champion of the Match!'}</p>
                    </div>
                </div>

                <div style="padding:20px;">
                    <h4 style="margin:0 0 10px; font-size:12.5px; color:#475569; text-transform:uppercase; letter-spacing:0.6px;">🔥 Mataji Yanayoshindaniwa (Waliolipa Pekee)</h4>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px; margin-bottom:18px;">
                        {crowns_html}
                    </div>
                    {action_area}
                    <div style="margin-top:16px;">
                        <h4 style="margin:0 0 8px; font-size:12.5px; color:#475569; text-transform:uppercase;">📊 Msimamo wa Jumla wa Washindani (Simu + Benki)</h4>
                        <table style="width:100%; border-collapse:collapse; font-size:13px; border:1px solid #e2e8f0;">
                            {board_rows}
                        </table>
                    </div>
                </div>
            </div>
            """

        if not cards_html:
            cards_html = """
            <div style="background:white; padding:45px 20px; border-radius:16px; text-align:center; border:1px dashed #cbd5e1;">
                <div style="font-size:42px; margin-bottom:10px;">👑</div>
                <h3 style="margin:0 0 8px;">Hakuna Shindano la VIP Lililofunguliwa Kwa Sasa</h3>
                <p style="margin:0; color:#64748b;">Mechi na matukio ya King, Queen, na Champion of the Match vitawekwa hapa hivi punde.</p>
            </div>
            """

    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>GOPHIGO VIP — King, Queen &amp; Champion of the Match</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
        {get_navbar(request)}
        <div style="max-width:1040px; margin:25px auto; padding:0 16px;">
            {alert_html}
            <div style="background:linear-gradient(135deg, #0f172a 0%, #1e1b4b 60%, #78350f 100%); color:white; padding:30px 26px; border-radius:20px; margin-bottom:24px; box-shadow:0 12px 30px rgba(15,23,42,0.2);">
                <span style="background:rgba(250,204,21,0.18); border:1px solid rgba(250,204,21,0.45); color:#facc15; padding:5px 14px; border-radius:999px; font-size:12px; font-weight:800; letter-spacing:1px;">
                    👑 ROYAL MATCH HONORS • SIMU &amp; BENKI
                </span>
                <h1 style="margin:12px 0 8px; font-size:clamp(24px, 4.2vw, 35px); font-weight:900;">
                    KING, QUEEN &amp; <span style="color:#facc15;">CHAMPION OF THE MATCH</span>
                </h1>
                <p style="margin:0; color:#cbd5e1; font-size:15px; max-width:760px; line-height:1.6;">
                    Fungua Akaunti yako ya GOPHIGO (<strong>GPH-XXXX</strong>) na uweke au uongeze dau kupitia <strong>Simu (Snippe)</strong> au <strong>Benki</strong>. Malipo yakisoma tu, dau lako linajumlishwa na kupanda ubaoni!
                </p>
            </div>
            {account_banner}
            {cards_html}
        </div>
        <script>
        function updateVipCountdowns() {{
            document.querySelectorAll('.vip-countdown').forEach(function(el) {{
                var endStr = el.getAttribute('data-ends');
                if (!endStr) {{
                    el.textContent = '🟢 MNADA UKO WAZI';
                    return;
                }}
                var diff = new Date(endStr).getTime() - Date.now();
                if (diff <= 0) {{
                    el.textContent = '🔒 MNADA UMEFUNGWA';
                    el.style.background = '#dc2626';
                    el.style.color = '#ffffff';
                    return;
                }}
                var hrs = Math.floor(diff / 3600000);
                var mins = Math.floor((diff % 3600000) / 60000);
                var secs = Math.floor((diff % 60000) / 1000);
                el.textContent = '⏳ Zimebaki: ' + hrs + 's ' + mins + 'd ' + secs + 'sek';
            }});
        }}
        updateVipCountdowns();
        setInterval(updateVipCountdowns, 1000);
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/vip-bidding/pay-mobile")
def initiate_vip_mobile_payment(
    request: Request,
    auction_id: int = Form(...),
    account_number: str = Form(...),
    pay_phone: str = Form(...),
    amount: float = Form(...),
    media_code: str = Form(""),
):
    from urllib.parse import quote
    import uuid
    import httpx

    acc_no = account_number.strip().upper()
    norm_phone = _normalize_tz_phone(pay_phone)
    pay_amount = float(amount)

    with Session(engine) as session:
        member = session.exec(
            select(GophigoMemberAccount).where(GophigoMemberAccount.account_number == acc_no)
        ).first()
        item = session.get(VipAuctionItem, auction_id)
        if not member or not item or not item.is_active:
            return RedirectResponse(f"/vip-bidding?acc={acc_no}&err={quote('Akaunti au shindano halikupatikana.')}", status_code=303)

        if item.ends_at:
            end_dt = item.ends_at if item.ends_at.tzinfo else item.ends_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= end_dt:
                return RedirectResponse(f"/vip-bidding?acc={acc_no}&err={quote('Muda wa kuweka dau umefungwa!')}", status_code=303)

        cat_totals = session.exec(
            select(VipBidderTotal)
            .where(VipBidderTotal.auction_id == item.id, VipBidderTotal.bidder_type == member.account_type)
            .order_by(VipBidderTotal.total_paid.desc())
        ).all()

        top_leader_amt = cat_totals[0].total_paid if cat_totals else 0.0
        my_prev_obj = next((t for t in cat_totals if t.account_number == acc_no), None)
        my_prev_amt = my_prev_obj.total_paid if my_prev_obj else 0.0
        my_new_total = my_prev_amt + pay_amount

        required_target = (top_leader_amt + item.min_increment) if top_leader_amt > 0 else item.starting_price
        if my_new_total < required_target:
            needed_topup = required_target - my_prev_amt
            err_msg = f"Dau lako la sasa ni TZS {my_prev_amt:,.0f}. Ili kufikia angalau TZS {required_target:,.0f}, lipa nyongeza ya angalau TZS {needed_topup:,.0f}!"
            return RedirectResponse(f"/vip-bidding?acc={acc_no}&err={quote(err_msg)}", status_code=303)

        # Mgao wa 50% Partner / 40% GOPHIGO / 10% Media
        gophigo_cut = round(pay_amount * 0.40, 2)
        media_cut = round(pay_amount * 0.10, 2)
        partner_cut = round(pay_amount - gophigo_cut - media_cut, 2)
        pay_ref = f"VIP-{uuid.uuid4().hex[:10].upper()}"

        pay_rec = VipBidPayment(
            auction_id=item.id,
            account_number=acc_no,
            bidder_type=member.account_type,
            bidder_name=member.full_name,
            phone_number=norm_phone,
            payment_method="Mobile",
            amount=pay_amount,
            partner_share=partner_cut,
            gophigo_fee=gophigo_cut,
            media_share=media_cut,
            media_code=media_code.strip().upper() or "MEDIA_POOL",
            payment_ref=pay_ref,
            status="Pending",
        )

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        webhook_url = f"{str(request.base_url).rstrip('/')}/vip-bidding/webhook"
        if snippe_key:
            try:
                payload = {
                    "payment_type": "mobile",
                    "details": {"amount": int(pay_amount), "currency": "TZS"},
                    "phone_number": norm_phone,
                    "customer": {
                        "firstname": member.full_name.split()[0],
                        "lastname": member.full_name.split()[-1],
                        "email": member.email or f"{acc_no.lower()}@gophigo.co.tz",
                    },
                    "webhook_url": webhook_url,
                    "metadata": {"payment_ref": pay_ref, "account_number": acc_no},
                }
                resp = httpx.post(
                    "https://api.snippe.sh/v1/payments",
                    json=payload,
                    headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                    timeout=15.0,
                )
                data = resp.json() if resp.status_code in (200, 201) else {}
                pay_rec.snippe_reference = (data.get("data") or {}).get("reference") or data.get("reference")
            except Exception as e:
                print("Snippe VIP push error:", e)

        session.add(pay_rec)
        session.commit()

    info_msg = f"Ombi la malipo la TZS {pay_amount:,.0f} (Akaunti {acc_no}) limetumwa kwenye simu {pay_phone}. Weka PIN — yakisoma tu, dau lako linapanda ubaoni!"
    return RedirectResponse(f"/vip-bidding?acc={acc_no}&msg={quote(info_msg)}&ref={pay_ref}", status_code=303)

@app.post("/vip-bidding/pay-bank")
def submit_vip_bank_payment(
    auction_id: int = Form(...),
    account_number: str = Form(...),
    amount: float = Form(...),
    media_code: str = Form(""),
    bank_receipt: UploadFile = File(...),
):
    from urllib.parse import quote
    import uuid

    acc_no = account_number.strip().upper()
    pay_amount = float(amount)

    with Session(engine) as session:
        member = session.exec(
            select(GophigoMemberAccount).where(GophigoMemberAccount.account_number == acc_no)
        ).first()
        item = session.get(VipAuctionItem, auction_id)
        if not member or not item or not item.is_active:
            return RedirectResponse(f"/vip-bidding?acc={acc_no}&err={quote('Akaunti au shindano halikupatikana.')}", status_code=303)

        receipt_url = None
        if bank_receipt and bank_receipt.filename:
            up = cloudinary.uploader.upload(bank_receipt.file, folder="gophigo_bank_receipts", resource_type="auto")
            receipt_url = up.get("secure_url")

        gophigo_cut = round(pay_amount * 0.40, 2)
        media_cut = round(pay_amount * 0.10, 2)
        partner_cut = round(pay_amount - gophigo_cut - media_cut, 2)
        pay_ref = f"BNK-{uuid.uuid4().hex[:10].upper()}"

        session.add(
            VipBidPayment(
                auction_id=item.id,
                account_number=acc_no,
                bidder_type=member.account_type,
                bidder_name=member.full_name,
                phone_number=member.phone_number,
                payment_method="Bank",
                amount=pay_amount,
                partner_share=partner_cut,
                gophigo_fee=gophigo_cut,
                media_share=media_cut,
                media_code=media_code.strip().upper() or "MEDIA_POOL",
                payment_ref=pay_ref,
                bank_receipt_url=receipt_url,
                status="Pending-Bank",
            )
        )
        session.commit()

    ok_msg = f"Risiti ya benki ya TZS {pay_amount:,.0f} kwa akaunti {acc_no} imepokelewa! Ikithibitishwa tu, kiasi hiki kitajumlishwa kwenye dau lako."
    return RedirectResponse(f"/vip-bidding?acc={acc_no}&msg={quote(ok_msg)}", status_code=303)
    
@app.post("/vip-bidding/webhook")
async def vip_bidding_webhook(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"status": "ignored", "reason": "invalid json"}, status_code=400)

    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    event_status = str(
        payload.get("status")
        or data.get("status")
        or payload.get("event")
        or ""
    ).lower()

    metadata = data.get("metadata") or payload.get("metadata") or {}
    pay_ref = str(
        metadata.get("payment_ref")
        or metadata.get("bid_reference")
        or metadata.get("purchase_reference")
        or ""
    ).strip()
    snippe_tx_id = str(data.get("reference") or data.get("id") or "").strip()

    if not any(word in event_status for word in ("paid", "completed", "success", "succeeded")):
        return JSONResponse({"status": "acknowledged", "state": event_status})

    with Session(engine) as session:
        pay = None
        if pay_ref:
            pay = session.exec(
                select(VipBidPayment).where(VipBidPayment.payment_ref == pay_ref)
            ).first()
        if not pay and snippe_tx_id:
            pay = session.exec(
                select(VipBidPayment).where(VipBidPayment.snippe_reference == snippe_tx_id)
            ).first()

        if not pay:
            return JSONResponse({"status": "not_found", "reference": pay_ref or snippe_tx_id})

        if pay.status == "Paid":
            return JSONResponse({"status": "already_processed"})

        if snippe_tx_id and not pay.snippe_reference:
            pay.snippe_reference = snippe_tx_id

        _apply_paid_vip_payment(session, pay)
        session.commit()

    return JSONResponse({"status": "ok", "reference": pay.payment_ref})
    
@app.get("/vip-bidding/verify/{pay_ref}")
def verify_vip_payment_manual(pay_ref: str, acc: str = ""):
    from urllib.parse import quote
    import httpx

    with Session(engine) as session:
        pay = session.exec(select(VipBidPayment).where(VipBidPayment.payment_ref == pay_ref)).first()
        if not pay:
            return RedirectResponse(f"/vip-bidding?acc={acc}&err={quote('Kumbukumbu haikupatikana.')}", status_code=303)
        if pay.status == "Paid":
            return RedirectResponse(f"/vip-bidding?acc={pay.account_number}&msg={quote('Malipo yameshasoma na dau lako liko ubaoni!')}", status_code=303)

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        if snippe_key and pay.snippe_reference:
            try:
                r = httpx.get(
                    f"https://api.snippe.sh/v1/payments/{pay.snippe_reference}",
                    headers={"Authorization": f"Bearer {snippe_key}"},
                    timeout=12.0,
                )
                if r.status_code == 200:
                    st = str(((r.json().get("data") or {}).get("status")) or "").lower()
                    if st in ("completed", "paid", "success", "succeeded"):
                        _apply_paid_vip_payment(session, pay)
                        session.commit()
                        return RedirectResponse(
                            f"/vip-bidding?acc={pay.account_number}&msg={quote('Hongera! Malipo yamesoma na dau limejumlishwa ubaoni!')}",
                            status_code=303,
                        )
            except Exception as e:
                print("Verify VIP error:", e)

        target_acc = acc or pay.account_number

    return RedirectResponse(
        f"/vip-bidding?acc={target_acc}&msg={quote('Malipo bado hayajasoma. Subiri sekunde chache kisha bonyeza tena Hakiki Malipo.')}&ref={pay_ref}",
        status_code=303,
    )
@app.get("/lipapolepole/lookup")
def lookup_lipapolepole_plan(code: str):
    clean_code = code.strip().upper()
    if not clean_code.startswith("LPP-"):
        clean_code = f"LPP-{clean_code}"
    return RedirectResponse(f"/lipapolepole/plan/{clean_code}", status_code=303)


@app.post("/lipapolepole/start")
def start_lipapolepole_plan(
    customer_name: str = Form(...),
    phone_number: str = Form(...),
    event_id: int = Form(...),
    cohort_id: int = Form(...),
    initial_amount: float = Form(...),
):
    with Session(engine) as session:
        event = session.get(LipaPolepoleEvent, event_id)
        if not event:
            return RedirectResponse("/lipapolepole?error=event_not_found", status_code=303)

        code = generate_plan_code()
        plan = LipaPolepolePlan(
            plan_code=code,
            customer_name=customer_name.strip(),
            phone_number=phone_number.strip(),
            event_id=event.id,
            cohort_id=cohort_id,
            target_amount=event.total_price,
            amount_paid=0.0,
        )
        session.add(plan)
        session.commit()
        session.refresh(plan)
        return RedirectResponse(f"/lipapolepole/plan/{plan.plan_code}?pay={initial_amount}", status_code=303)


@app.get("/lipapolepole/plan/{plan_code}", response_class=HTMLResponse)
def view_lipapolepole_plan(request: Request, plan_code: str, pay: float = 0):
    with Session(engine) as session:
        process_auto_rollovers(session)
        plan = session.exec(
            select(LipaPolepolePlan).where(LipaPolepolePlan.plan_code == plan_code.upper())
        ).first()
        if not plan:
            return HTMLResponse(
                f"{get_navbar(request)}<div style='text-align:center; padding:60px 15px;'><h2>Mpango ({plan_code}) haukupatikana.</h2><a href='/lipapolepole'>Rudi LipaPolepole</a></div>{FOOTER}",
                status_code=404,
            )

        event = session.get(LipaPolepoleEvent, plan.event_id)
        cohort = session.get(LipaPolepoleCohort, plan.cohort_id)
        balance = max(0.0, plan.target_amount - plan.amount_paid)
        pct = min(100.0, (plan.amount_paid / plan.target_amount * 100.0) if plan.target_amount > 0 else 0)
        suggested_pay = int(pay) if pay > 0 else int(min(balance, event.min_installment if event else 20000))

        ticket_banner = ""
        if plan.status == "completed" and plan.ticket_code:
            ticket_banner = f'<div style="background:#d4edda; color:#155724; padding:16px; border-radius:10px; margin:16px 0; font-weight:bold;">🎉 Hongera! Umekamilisha 100%. Namba yako ya Tiketi: {plan.ticket_code}</div>'

        return f"""
        <html>
        <head>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Mpango {plan.plan_code} — GOPHIGO LipaPolepole</title>
        </head>
        <body style="font-family: Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
            {get_navbar(request)}
            <div style="max-width:650px; margin:30px auto; background:white; padding:26px; border-radius:14px; box-shadow:0 3px 12px rgba(0,0,0,0.08);">
                <span style="background:#2c3e50; color:#f1c40f; padding:5px 12px; border-radius:20px; font-weight:bold; font-size:13px;">Namba ya Mpango: {plan.plan_code}</span>
                <h2 style="margin:12px 0 4px;">{event.title if event else 'Tukio la Gophigo'}</h2>
                <p style="margin:0 0 14px; color:#555;">Mteja: <strong>{plan.customer_name}</strong> ({plan.phone_number})<br>
                Msimu wa Sasa: <strong>{cohort.cohort_name if cohort else 'Inapangwa'}</strong> (Auto-Rollovers: {plan.rollover_count})</p>
                {ticket_banner}
                <div style="background:#ecf0f1; border-radius:10px; height:18px; overflow:hidden; margin:14px 0;">
                    <div style="background:#27ae60; width:{pct:.1f}%; height:100%;"></div>
                </div>
                <p style="font-size:15px;">Umelipa: <strong>TZS {plan.amount_paid:,.0f}</strong> / TZS {plan.target_amount:,.0f} ({pct:.1f}%)<br>
                Salio Lililobaki: <strong style="color:#e74c3c;">TZS {balance:,.0f}</strong></p>
                <form method="post" action="/payments/lipapolepole-checkout" style="margin-top:18px; display:grid; gap:10px;">
                    <input type="hidden" name="plan_code" value="{plan.plan_code}">
                    <label style="font-weight:bold; font-size:14px;">Kiasi unacholipa sasa (TZS):</label>
                    <input type="number" name="amount" min="1000" max="{int(balance) if balance > 0 else 10000000}" value="{suggested_pay}" required style="padding:12px; border:1px solid #ccc; border-radius:8px; font-size:16px;">
                    <button type="submit" style="background:#27ae60; color:white; border:none; padding:14px; border-radius:8px; font-weight:bold; font-size:16px; cursor:pointer;">Lipa kwa Simu (M-Pesa / Mixx / Airtel)</button>
                </form>
            </div>
            {FOOTER}
        </body>
        </html>
        """
@app.get("/admin/books", response_class=HTMLResponse)
def admin_manage_books(request: Request, msg: str = "", err: str = ""):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        books = session.exec(
            select(Product)
            .where(Product.category == "Book")
            .order_by(Product.id.desc())
        ).all()

        rows = ""
        for b in books:
            author = session.get(Author, b.author_id) if b.author_id else None
            author_name = (author.fullname if (author and author.fullname) else (author.email if author else "Unknown")).replace("<", "&lt;")
            cover = getattr(b, "cover_image", None) or "https://via.placeholder.com/50x70?text=Book"
            title_txt = str(getattr(b, "title", None) or "Untitled").replace("<", "&lt;")
            code_txt = str(getattr(b, "product_code", None) or "-").replace("<", "&lt;")
            pdf_link = f'<a href="{b.file_url}" target="_blank" style="color:#2563eb; font-size:12px; font-weight:bold;">📄 Fungua PDF</a>' if getattr(b, "file_url", None) else '<span style="color:#94a3b8; font-size:12px;">Hakuna PDF</span>'

            st_val = getattr(b, "status", None) or "Pending Review"
            st_color = "#16a34a" if st_val == "Approved" else ("#dc2626" if st_val == "Rejected" else "#d97706")

            rows += f"""
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:10px; vertical-align:top;">
                    <img src="{cover}" style="width:48px; height:68px; object-fit:cover; border-radius:6px; border:1px solid #cbd5e1;">
                </td>
                <td style="padding:10px; vertical-align:top;">
                    <strong style="font-size:15px; color:#0f172a;">{title_txt}</strong><br>
                    <small style="color:#64748b;">Mwandishi: {author_name} • Code: {code_txt}</small><br>
                    <div style="margin-top:4px;">{pdf_link}</div>
                </td>
                <td style="padding:10px; vertical-align:top; font-weight:700; color:#16a34a;">
                    TZS {float(getattr(b, "price", 0) or 0):,.0f}
                </td>
                <td style="padding:10px; vertical-align:top;">
                    <div style="color:{st_color}; font-weight:800; margin-bottom:6px;">{st_val}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <form method="post" action="/admin/books/approve/{b.id}" style="margin:0;">
                            <button type="submit" style="background:#16a34a; color:#fff; border:none; padding:6px 11px; border-radius:6px; cursor:pointer; font-size:12px; font-weight:700;">✓ Approve</button>
                        </form>
                        <form method="post" action="/admin/books/reject/{b.id}" style="margin:0;">
                            <button type="submit" style="background:#dc2626; color:#fff; border:none; padding:6px 11px; border-radius:6px; cursor:pointer; font-size:12px; font-weight:700;">✕ Reject</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

        if not rows:
            rows = '<tr><td colspan="4" style="padding:20px; text-align:center; color:#64748b;">Hakuna vitabu vilivyopakiwa bado.</td></tr>'

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return HTMLResponse(f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Admin — Simamia Vitabu (Books)</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f1f5f9; margin:0; color:#0f172a;">
    {get_navbar(request)}
    <div style="max-width:1020px; margin:26px auto; padding:0 15px;">
        <div style="background:#fff; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,.06); overflow-x:auto;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px; flex-wrap:wrap; gap:10px;">
                <h2 style="margin:0;">📚 Simamia &amp; Approve Vitabu (Books)</h2>
                <a href="/admin" style="text-decoration:none; background:#1e293b; color:#fff; padding:7px 12px; border-radius:6px; font-size:13px; font-weight:700;">Admin Home</a>
            </div>
            {banner}
            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                <thead>
                    <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                        <th style="padding:10px;">Jalada</th>
                        <th style="padding:10px;">Kitabu &amp; Mwandishi</th>
                        <th style="padding:10px;">Bei</th>
                        <th style="padding:10px;">Hali &amp; Hatua</th>
                    </tr>
                </thead>
                <tbody>{rows}</tbody>
            </table>
        </div>
    </div>
    {FOOTER}
</body>
</html>""")


@app.post("/admin/books/approve/{product_id}")
def admin_approve_book(request: Request, product_id: int):
    from urllib.parse import quote
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        b = session.get(Product, product_id)
        if b and b.category == "Book":
            b.status = "Approved"
            session.add(b)
            session.commit()
            return RedirectResponse(url=f"/admin/books?msg={quote(f'Kitabu \"{b.title}\" kimeidhinishwa!')}", status_code=303)
    return RedirectResponse(url="/admin/books", status_code=303)


@app.post("/admin/books/reject/{product_id}")
def admin_reject_book(request: Request, product_id: int):
    from urllib.parse import quote
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        b = session.get(Product, product_id)
        if b and b.category == "Book":
            b.status = "Rejected"
            session.add(b)
            session.commit()
            return RedirectResponse(url=f"/admin/books?err={quote(f'Kitabu \"{b.title}\" kimekataliwa.')}", status_code=303)
    return RedirectResponse(url="/admin/books", status_code=303)


@app.get("/admin/lipapolepole", response_class=HTMLResponse)
def admin_lipapolepole_page(request: Request):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login?next=/admin/lipapolepole", status_code=303)

    with Session(engine) as session:
        events = session.exec(select(LipaPolepoleEvent).order_by(LipaPolepoleEvent.id.desc())).all()
        cohorts = session.exec(select(LipaPolepoleCohort)).all()
        plans = session.exec(select(LipaPolepolePlan)).all()

        rows = ""
        for ev in events:
            ev_cohorts = ", ".join(
                f"{c.cohort_name} ({c.event_date})" for c in cohorts if c.event_id == ev.id
            )
            ev_plans = [p for p in plans if p.event_id == ev.id]
            collected = sum(p.amount_paid for p in ev_plans)
            thumb = ev.cover_image or "https://via.placeholder.com/80x55?text=No+Img"
            toggle_btn = (
                f'<form method="post" action="/admin/lipapolepole/toggle-status/{ev.id}" style="margin-top:6px;">'
                f'<button type="submit" style="background:#e74c3c; color:white; border:none; padding:5px 10px; border-radius:5px; font-size:11.5px; font-weight:bold; cursor:pointer;">⏸️ Sitisha (Hewani)</button>'
                f'</form>'
                if ev.is_active
                else f'<form method="post" action="/admin/lipapolepole/toggle-status/{ev.id}" style="margin-top:6px;">'
                     f'<button type="submit" style="background:#27ae60; color:white; border:none; padding:6px 12px; border-radius:5px; font-size:12px; font-weight:bold; cursor:pointer;">✅ Approve &amp; Weka Hewani</button>'
                     f'</form>'
            )
            rows += f"""
            <tr style="border-bottom:1px solid #eee;">
                <td style="padding:10px;">
                    <img src="{thumb}" style="width:76px; height:52px; object-fit:cover; border-radius:6px; border:1px solid #ddd; display:block; margin-bottom:6px;">
                    <form method="post" action="/admin/lipapolepole/update-image/{ev.id}" enctype="multipart/form-data" style="display:flex; flex-direction:column; gap:4px;">
                        <input type="file" name="cover_file" accept="image/*" required style="font-size:11px; max-width:150px;">
                        <button type="submit" style="background:#3498db; color:white; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:bold; cursor:pointer; width:fit-content;">📷 Badili Picha</button>
                    </form>
                </td>
                <td style="padding:10px;"><strong>{ev.title}</strong><br><small>{ev.category} • {ev.location}</small></td>
                <td style="padding:10px;">TZS {ev.total_price:,.0f}<br><small style="color:#27ae60;">Kianzio: {ev.min_deposit_pct:.0f}% • Awamu: TZS {ev.min_installment:,.0f}</small></td>
                <td style="padding:10px;"><small>{ev_cohorts or 'Hakuna msimu'}</small></td>
                <td style="padding:10px;">Wateja: {len(ev_plans)}<br><strong>TZS {collected:,.0f}</strong>{toggle_btn}</td>
            </tr>
            """

    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Admin — GOPHIGO LipaPolepole</title>
    </head>
    <body style="font-family: Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:960px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:24px;">
                <h2 style="margin-top:0;">➕ Ongeza Tukio la LipaPolepole & Misimu Yake</h2>
                <form method="post" action="/admin/lipapolepole/create" enctype="multipart/form-data" style="display:grid; gap:14px;">
                    <div>
                        <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">Jina la Tukio / Kifurushi</label>
                        <input type="text" name="title" placeholder="Mfano: Zanzibar VIP Yacht Cruise 2027" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                    </div>
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">Aina ya Tukio (Category)</label>
                            <select name="category" style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                                <option value="Cruise">Cruise</option>
                                <option value="Vacation">Vacation / Safari</option>
                                <option value="Concert">Big Concert</option>
                                <option value="Football">Football VIP Package</option>
                            </select>
                        </div>
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">Eneo / Mkoa</label>
                            <input type="text" name="location" placeholder="Mfano: Zanzibar / Serengeti / Dar" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                        </div>
                    </div>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px; background:#f8fafc; padding:14px; border-radius:10px; border:1px solid #e2e8f0;">
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">1. Bei Kamili ya Kifurushi (TZS)</label>
                            <input type="number" name="total_price" placeholder="Mfano: 600000" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                            <small style="color:#64748b; font-size:11.5px;">Jumla kuu ambayo mteja atamalizia (100%).</small>
                        </div>
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">2. Kianzio cha Kwanza (%)</label>
                            <input type="number" name="min_deposit_pct" value="20" min="5" max="100" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                            <small style="color:#64748b; font-size:11.5px;">Asilimia ya kuanzia (mfano 20% ya 600,000 = 120,000).</small>
                        </div>
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">3. Kiwango cha Chini cha Awamu (TZS)</label>
                            <input type="number" name="min_installment" value="20000" min="1000" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                            <small style="color:#64748b; font-size:11.5px;">Kiasi kidogo zaidi kwa kila rejesho linalofuata.</small>
                        </div>
                    </div>
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; background:#f0fdf4; padding:14px; border-radius:10px; border:1px solid #bbf7d0;">
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">📸 Pakia Picha ya Tangazo (Kutoka Kifaa Chako)</label>
                            <input type="file" name="cover_file" accept="image/*" style="width:100%; padding:8px; background:white; border:1px solid #ccc; border-radius:8px;">
                            <small style="color:#15803d; font-size:11.5px;">Chagua picha ya JPG/PNG/WEBP (inapakiwa moja kwa moja).</small>
                        </div>
                        <div>
                            <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">Au Weka Link ya Picha (Hiari)</label>
                            <input type="url" name="cover_image" placeholder="https://res.cloudinary.com/..." style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                            <small style="color:#64748b; font-size:11.5px;">Tumia hii tu kama hujapakia faili upande wa kushoto.</small>
                        </div>
                    </div>
                    <div>
                        <label style="display:block; font-weight:bold; font-size:13px; margin-bottom:4px;">Maelezo Mafupi ya Kifurushi</label>
                        <textarea name="description" rows="2" placeholder="Andika kinachojumuishwa kwenye kifurushi hiki..." style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></textarea>
                    </div>
                    <h4 style="margin:6px 0 0;">📅 Weka Tarehe za Misimu 4 (Auto-Rollover Timetables)</h4>
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                        <div><label><small><strong>Msimu 1 (Machi):</strong></small></label><input type="date" name="date_1" required style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px;"></div>
                        <div><label><small><strong>Msimu 2 (Juni):</strong></small></label><input type="date" name="date_2" required style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px;"></div>
                        <div><label><small><strong>Msimu 3 (Julai):</strong></small></label><input type="date" name="date_3" required style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px;"></div>
                        <div><label><small><strong>Msimu 4 (Desemba):</strong></small></label><input type="date" name="date_4" required style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px;"></div>
                    </div>
                    <button type="submit" style="background:#27ae60; color:white; border:none; padding:12px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:15px;">Hifadhi Tukio & Misimu Yake</button>
                </form>
            </div>
            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <form method="post" action="/admin/lipapolepole/confirm-all-pending" style="margin-bottom:14px;">
                    <button type="submit" style="background:#e67e22; color:white; border:none; padding:9px 14px; border-radius:6px; font-weight:bold; cursor:pointer;">✅ Thibitisha Miamala ya LipaPolepole Iliyolipwa (Pending)</button>
                </form>
                <h3 style="margin-top:0;">Matukio Yaliyopo</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:10px;">Picha</th><th style="padding:10px;">Tukio</th><th style="padding:10px;">Bei & Masharti</th><th style="padding:10px;">Misimu</th><th style="padding:10px;">Makusanyo</th></tr></thead>
                    <tbody>{rows or '<tr><td colspan="5" style="padding:15px; text-align:center;">Bado hakuna tukio.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """
def _parse_any_date(d_str: str) -> Optional[date]:
    if not d_str or not d_str.strip():
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(d_str.strip(), fmt).date()
        except ValueError:
            continue
    return None
@app.post("/admin/lipapolepole/create")
def admin_lipapolepole_create(
    request: Request,
    title: str = Form(...),
    category: str = Form("Cruise"),
    location: str = Form(...),
    total_price: float = Form(...),
    min_deposit_pct: float = Form(20.0),
    min_installment: float = Form(20000.0),
    cover_file: Optional[UploadFile] = File(None),
    cover_image: str = Form(""),
    description: str = Form(""),
    date_1: str = Form(""),
    date_2: str = Form(""),
    date_3: str = Form(""),
    date_4: str = Form(""),
):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login", status_code=303)

    try:
        final_cover_url = cover_image.strip() or None
        if cover_file and cover_file.filename:
            up = cloudinary.uploader.upload(
                cover_file.file,
                folder="gophigo_lipapolepole",
                resource_type="image",
            )
            if up.get("secure_url"):
                final_cover_url = up["secure_url"]

        with Session(engine) as session:
            ev = LipaPolepoleEvent(
                organizer_id=1,
                title=title.strip(),
                category=category,
                location=location.strip(),
                total_price=float(total_price),
                min_deposit_pct=float(min_deposit_pct),
                min_installment=float(min_installment),
                cover_image=final_cover_url,
                description=description.strip() or None,
            )
            session.add(ev)
            session.commit()
            session.refresh(ev)

            seasons = [
                ("Msimu wa Machi", date_1, 1),
                ("Msimu wa Juni", date_2, 2),
                ("Msimu wa Julai", date_3, 3),
                ("Msimu wa Desemba", date_4, 4),
            ]
            for label, d_str, seq in seasons:
                parsed_d = _parse_any_date(d_str)
                if parsed_d:
                    session.add(
                        LipaPolepoleCohort(
                            event_id=ev.id,
                            cohort_name=f"{label} {parsed_d.year}",
                            event_date=parsed_d,
                            sequence_order=seq,
                        )
                    )
            session.commit()

        return RedirectResponse("/admin/lipapolepole", status_code=303)
    except Exception as e:
        print("LipaPolepole Create Error:", e)
        return HTMLResponse(
            f"{get_navbar(request)}<div style='max-width:600px; margin:50px auto; background:white; padding:25px; border-radius:10px;'><h2>Hitilafu Wakati wa Kuhifadhi</h2><p style='color:#e74c3c;'>{e}</p><a href='/admin/lipapolepole'>Rudi Nyuma</a></div>{FOOTER}",
            status_code=500,
        )


@app.post("/admin/lipapolepole/update-image/{event_id}")
def admin_lipapolepole_update_image(
    request: Request,
    event_id: int,
    cover_file: UploadFile = File(...),
):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login", status_code=303)

    if cover_file and cover_file.filename:
        up = cloudinary.uploader.upload(
            cover_file.file,
            folder="gophigo_lipapolepole",
            resource_type="image",
        )
        secure_url = up.get("secure_url")
        if secure_url:
            with Session(engine) as session:
                ev = session.get(LipaPolepoleEvent, event_id)
                if ev:
                    ev.cover_image = secure_url
                    session.add(ev)
                    session.commit()

    return RedirectResponse("/admin/lipapolepole", status_code=303)
        

@app.post("/admin/lipapolepole/confirm-all-pending")
def admin_confirm_pending_lpp(request: Request):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login", status_code=303)

    with Session(engine) as session:
        pending_list = session.exec(
            select(LipaPolepoleInstallment).where(LipaPolepoleInstallment.status == "pending")
        ).all()
        for inst in pending_list:
            inst.status = "paid"
            session.add(inst)
            plan = session.get(LipaPolepolePlan, inst.plan_id)
            if plan:
                plan.amount_paid = round(float(plan.amount_paid) + float(inst.amount), 2)
                plan.updated_at = datetime.now(timezone.utc)
                if plan.amount_paid >= plan.target_amount:
                    plan.status = "completed"
                    if not plan.ticket_code:
                        plan.ticket_code = f"VIP-{random.randint(100000, 999999)}"
                session.add(plan)
        session.commit()

    return RedirectResponse("/admin/lipapolepole", status_code=303)

@app.post("/admin/lipapolepole/toggle-status/{event_id}")
def admin_lipapolepole_toggle_status(request: Request, event_id: int):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login", status_code=303)

    with Session(engine) as session:
        ev = session.get(LipaPolepoleEvent, event_id)
        if ev:
            ev.is_active = not bool(ev.is_active)
            session.add(ev)
            session.commit()

    return RedirectResponse("/admin/lipapolepole", status_code=303)
@app.get("/admin/vip-bidding", response_class=HTMLResponse)
def admin_vip_bidding_page(request: Request):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login?next=/admin/vip-bidding", status_code=303)

    with Session(engine) as session:
        payments = session.exec(select(VipBidPayment).order_by(VipBidPayment.id.desc())).all()
        rows = ""
        for p in payments[:40]:
            receipt_link = f'<a href="{p.bank_receipt_url}" target="_blank" style="color:#2563eb; font-size:12px;">📄 Angalia Risiti</a>' if p.bank_receipt_url else ""
            approve_btn = (
                f'<form method="post" action="/admin/vip-bidding/approve-bank/{p.id}" style="display:inline;">'
                f'<button type="submit" style="background:#16a34a; color:white; border:none; padding:5px 10px; border-radius:6px; font-size:11.5px; font-weight:bold; cursor:pointer;">✅ Thibitisha Benki</button>'
                f'</form>'
                if p.status == "Pending-Bank"
                else ""
            )
            rows += f"""
            <tr style="border-bottom:1px solid #eee;">
                <td style="padding:9px;"><strong>{p.account_number}</strong><br><small>{_vip_award_label(p.bidder_type)}</small></td>
                <td style="padding:9px;">{p.bidder_name}<br><small>{p.payment_method} • {p.phone_number}</small></td>
                <td style="padding:9px;"><strong>TZS {p.amount:,.0f}</strong><br><small style="color:#64748b;">50% TFF: {p.partner_share:,.0f} | 40% Gophigo: {p.gophigo_fee:,.0f} | 10% Media: {p.media_share:,.0f} ({p.media_code or 'POOL'})</small></td>
                <td style="padding:9px;"><strong>{p.status}</strong><br>{receipt_link} {approve_btn}</td>
            </tr>
            """

    return f"""
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Admin — GOPHIGO VIP Bidding (50/40/10)</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
        {get_navbar(request)}
        <div style="max-width:980px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:22px;">
                <h2 style="margin-top:0;">👑 Fungua Shindano la King, Queen &amp; Champion of the Match</h2>
                <form method="post" action="/admin/vip-bidding/create" enctype="multipart/form-data" style="display:grid; gap:12px;">
                    <input type="text" name="title" placeholder="Jina la Mechi / Tukio (mfano: Simba vs Yanga — Kariakoo Derby)" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                        <input type="text" name="category" value="Football Derby" placeholder="Aina ya Tukio" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                        <input type="text" name="location" placeholder="Uwanja / Eneo" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                    </div>
                    <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:10px;">
                        <div><label><small><strong>Dau la Kuanzia (TZS)</strong></small></label><input type="number" name="starting_price" value="100000" min="5000" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px; box-sizing:border-box;"></div>
                        <div><label><small><strong>Ongezeko la Chini (TZS)</strong></small></label><input type="number" name="min_increment" value="10000" min="1000" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px; box-sizing:border-box;"></div>
                        <div><label><small><strong>Muda wa Kufunga (Saa 24 Kabla)</strong></small></label><input type="datetime-local" name="ends_at" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px; box-sizing:border-box;"></div>
                    </div>
                    <div>
                        <label><small><strong>Pakia Picha ya Mechi / Tukio</strong></small></label>
                        <input type="file" name="cover_file" accept="image/*" style="width:100%; padding:8px; border:1px solid #ccc; border-radius:8px; background:#f8fafc;">
                    </div>
                    <textarea name="description" rows="2" placeholder="Hadhi na zawadi watakazopata King, Queen na Champion of the Match..." style="padding:10px; border:1px solid #ccc; border-radius:8px;"></textarea>
                    <button type="submit" style="background:#0f172a; color:#facc15; border:none; padding:12px; border-radius:8px; font-weight:800; cursor:pointer; font-size:15px;">🚀 Weka Shindano Hewani</button>
                </form>
            </div>

            <div style="background:white; padding:20px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h3 style="margin-top:0;">Miamala ya Simu &amp; Benki (50% TFF / 40% GOPHIGO / 10% Media)</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:9px;">Akaunti &amp; Taji</th><th style="padding:9px;">Mshindani</th><th style="padding:9px;">Kiasi &amp; Mgao (50/40/10)</th><th style="padding:9px;">Hali</th></tr></thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:15px; text-align:center;">Bado hakuna muamala wa VIP.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/admin/vip-bidding/create")
def admin_vip_bidding_create(
    request: Request,
    title: str = Form(...),
    category: str = Form("Football Derby"),
    location: str = Form(...),
    starting_price: float = Form(100000.0),
    min_increment: float = Form(10000.0),
    ends_at: str = Form(""),
    cover_file: Optional[UploadFile] = File(None),
    description: str = Form(""),
):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login", status_code=303)

    parsed_end = None
    if ends_at and ends_at.strip():
        try:
            local_dt = datetime.strptime(ends_at.strip(), "%Y-%m-%dT%H:%M")
            parsed_end = local_dt.replace(tzinfo=timezone(timedelta(hours=3))).astimezone(timezone.utc)
        except ValueError:
            parsed_end = None

    final_cover = None
    if cover_file and cover_file.filename:
        up = cloudinary.uploader.upload(cover_file.file, folder="gophigo_vip", resource_type="image")
        final_cover = up.get("secure_url")

    with Session(engine) as session:
        session.add(
            VipAuctionItem(
                organizer_id=1,
                title=title.strip(),
                category=category.strip(),
                location=location.strip(),
                starting_price=float(starting_price),
                min_increment=float(min_increment),
                ends_at=parsed_end,
                cover_image=final_cover,
                description=description.strip() or None,
            )
        )
        session.commit()

    return RedirectResponse("/admin/vip-bidding", status_code=303)


@app.post("/admin/vip-bidding/approve-bank/{payment_id}")
def admin_approve_vip_bank_payment(request: Request, payment_id: int):
    if get_signed_cookie(request, "admin_session") != "true":
        return RedirectResponse("/admin-login", status_code=303)

    with Session(engine) as session:
        pay = session.get(VipBidPayment, payment_id)
        if pay and pay.status != "Paid":
            _apply_paid_vip_payment(session, pay)
            session.commit()

    return RedirectResponse("/admin/vip-bidding", status_code=303)
    
@app.on_event("startup")
async def startup_bus_worker():
    asyncio.create_task(start_bus_deadline_loop())
# --- PARTNER / AUTHOR DASHBOARD: REGISTER HOTEL OR APARTMENT (MIN 3 PHOTOS) ---


@app.get("/author/stays", response_class=HTMLResponse)
def author_manage_stays(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/stays", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/stays", status_code=303)

        stays = session.exec(
            select(Product).where(
                Product.author_id == author.id,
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
            pay_info = f"{p.payout_method or '-'}: {p.payout_account or 'Haijawekwa'}"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="background:{badge_bg}; color:white; padding:3px 8px; border-radius:4px; font-size:11px;">{p.category}</span>
                    <strong style="margin-left:6px;">{p.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d; margin-top:3px;">📸 Picha {len(pics)} • 💳 {pay_info}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{p.region or p.region_code} ({p.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{room_summary}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="color:#27ae60; font-weight:bold;">{p.status}</span>
                </td>
            </tr>
            """
        room_opts = ""
        stay_ids = [s.id for s in stays]
        for s in stays:
            s_rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == s.id)).all()
            for rm in s_rooms:
                room_opts += f'<option value="{s.id}:{rm.id}">{s.title} — {rm.room_type} (Jumla: {rm.total_rooms})</option>'

        my_blocks = session.exec(
            select(AvailabilityBlock)
            .where(AvailabilityBlock.product_id.in_(stay_ids or [0]))
            .order_by(AvailabilityBlock.start_date.desc())
        ).all()
        stay_map = {s.id: s.title for s in stays}
        block_rows = ""
        for b in my_blocks[:20]:
            block_rows += f"""
            <tr>
                <td style="padding:8px; border-bottom:1px solid #eee;"><strong>{stay_map.get(b.product_id, '-')}</strong></td>
                <td style="padding:8px; border-bottom:1px solid #eee;">{b.start_date} hadi {b.end_date}</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">Vyumba: {b.units_blocked} ({b.note or 'Walk-in'})</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">
                    <form action="/author/availability/unblock/{b.id}" method="POST" style="margin:0;">
                        <input type="hidden" name="redirect_to" value="/author/stays">
                        <button type="submit" style="background:#e74c3c; color:white; border:none; padding:4px 9px; border-radius:4px; cursor:pointer; font-size:11.5px;">🔓 Fungua</button>
                    </form>
                </td>
            </tr>
            """
        saved_phone = author.payout_account or author.phone_number or ""
        saved_name = author.payout_account_name or author.fullname or ""

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Sajili Hotel au Apartment Yako — Gophigo</title>
    </head>
    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px; border-left:4px solid #e74c3c;">
                <h3 style="margin:0 0 6px; color:#2c3e50;">🔒 Funga Chumba Kilichochukuliwa Nje ya Gophigo</h3>
                <p style="color:#7f8c8d; font-size:13px; margin-top:0;">Chagua chumba na tarehe ili wateja wa online waone mara moja kuwa kimejaa.</p>
                <form action="/author/availability/block-room" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:10px;"
                      onsubmit="var val=this.room_combo.value.split(':'); this.product_id.value=val[0]||''; this.room_id.value=val[1]||'';">
                    <input type="hidden" name="product_id" value="">
                    <input type="hidden" name="room_id" value="">
                    <input type="hidden" name="redirect_to" value="/author/stays">
                    <select name="room_combo" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        {room_opts or '<option value="">Sajili Hotel/Apartment kwanza</option>'}
                    </select>
                    <div><label style="font-size:11px;">Kuanzia:</label><input type="date" name="start_date" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:11px;">Hadi:</label><input type="date" name="end_date" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:11px;">Idadi ya Vyumba:</label><input type="number" name="units_blocked" value="1" min="1" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <input type="text" name="note" placeholder="Maelezo (mfano: Mgeni wa mlangoni)" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <button type="submit" style="background:#e74c3c; color:white; border:none; padding:10px; border-radius:6px; font-weight:bold; cursor:pointer;">🔒 Funga Chumba</button>
                </form>
                <div style="overflow-x:auto; margin-top:14px;">
                    <table style="width:100%; border-collapse:collapse; font-size:13px; text-align:left;">
                        <thead><tr style="background:#f8f9fa;"><th style="padding:8px;">Mali</th><th style="padding:8px;">Tarehe</th><th style="padding:8px;">Maelezo</th><th style="padding:8px;">Hatua</th></tr></thead>
                        <tbody>{block_rows or '<tr><td colspan="4" style="padding:12px; color:#7f8c8d; text-align:center;">Hakuna chumba kilichofungwa kwa sasa.</td></tr>'}</tbody>
                    </table>
                </div>
            </div>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:960px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <h2 style="margin:0 0 6px; color:#2c3e50;">🏨 Sajili Hotel au Apartment Yako</h2>
                <p style="color:#7f8c8d; font-size:13px; margin-top:0;">Weka picha zisizopungua 3 na Lipa Namba/Akaunti yako ili upokee 25% ya kianzio papo hapo.</p>
                <form id="stayRegForm" action="/author/stays/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px; margin-top:16px;">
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

                    <div style="grid-column: 1 / -1; background:#f8f9fa; padding:12px; border-radius:8px; border:1px solid #e1e8ed;">
                        <strong style="font-size:13px; color:#2c3e50; display:block; margin-bottom:8px;">💳 Taarifa za Kupokea Malipo (Lipa Namba, Simu au Benki):</strong>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select name="payout_method" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                                <optgroup label="🏪 Lipa Namba (Merchant Till / TANQR)">
                                    <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                                    <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas (Tigo)</option>
                                    <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                                    <option value="Lipa Namba - Halopesa">Lipa Namba - Halopesa</option>
                                    <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                                </optgroup>
                                <optgroup label="📱 Namba ya Simu ya Kawaida">
                                    <option value="Simu - M-Pesa">Simu - Vodacom M-Pesa</option>
                                    <option value="Simu - Mixx by Yas">Simu - Mixx by Yas</option>
                                    <option value="Simu - Airtel Money">Simu - Airtel Money</option>
                                    <option value="Simu - Halopesa">Simu - Halopesa</option>
                                </optgroup>
                                <optgroup label="🏦 Akaunti ya Benki">
                                    <option value="Benki - CRDB">Benki - CRDB</option>
                                    <option value="Benki - NMB">Benki - NMB</option>
                                    <option value="Benki - NBC">Benki - NBC</option>
                                    <option value="Benki - TCB">Benki - TCB</option>
                                </optgroup>
                            </select>
                            <input type="text" name="payout_account" value="{saved_phone}" placeholder="Weka Lipa Namba, Simu au Akaunti" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                            <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Lipa Namba / Mpokeaji" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#f8fbff; padding:14px; border-radius:8px; border:1.5px dashed #3498db;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <label style="font-size:13px; font-weight:bold; color:#2c3e50;">
                                📸 Picha za Mandhari (Nje, Chumba, Bafu/Sebule — Angalau 3):
                            </label>
                            <span id="photoCounterBadge" style="background:#e74c3c; color:white; padding:4px 10px; border-radius:12px; font-size:12px; font-weight:bold;">
                                Picha zilizochaguliwa: 0 (Zinahitajika 3+)
                            </span>
                        </div>

                        <input type="file" id="hiddenPhotosInput" name="photos" accept="image/*" multiple style="display:none;">
                        <input type="file" id="photoPickerBtn" accept="image/*" multiple style="display:none;">

                        <button type="button" onclick="document.getElementById('photoPickerBtn').click()" style="background:#3498db; color:white; border:none; padding:9px 16px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:13px;">
                            + Chagua / Ongeza Picha (Moja moja au Nyingi)
                        </button>

                        <div id="photoPreviewGrid" style="display:flex; flex-wrap:wrap; gap:10px; margin-top:12px;"></div>
                    </div>
                    <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px;">
                         <input type="checkbox" id="acceptStayTerms" name="accept_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                         <label for="acceptStayTerms" style="font-size:12.5px; color:#78350f; line-height:1.5; cursor:pointer;">
                                <strong>Mkataba &amp; Uwajibikaji (Terms &amp; Conditions):</strong> Ninakubali Vigezo na Masharti ya <strong>GOPHIGO</strong>. Ninathibitisha kuwa vyumba, bei, na picha nilizopakia ni halisi, na nitawajibika kikamilifu kwa hasara au usumbufu wowote utakaosababishwa na upande wangu kwa mgeni.
                         </label>
                    </div>

 
                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:12px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1; font-size:15px;">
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
        <script>
        </script>
        {FOOTER}
    </body>
    </html>
    """

@app.post("/author/stays/add")
async def author_add_stay_property(
    request: Request,
    category: str = Form(...),
    title: str = Form(...),
    region_code: str = Form(...),
    district: str = Form(""),
    room_type: str = Form(...),
    rate_per_night: float = Form(...),
    total_rooms: int = Form(4),
    payout_method: str = Form(...),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    accept_terms: str = Form(""),
    photos: list[UploadFile] = File(...),
):
    if accept_terms != "yes":
        return HTMLResponse(
            "<script>alert('❌ Lazima ukubali Vigezo na Masharti (Terms & Conditions) kabla ya kusajili Hotel au Apartment!'); window.history.back();</script>",
            status_code=400,
        )

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/stays", status_code=303)

    valid_photos = [p for p in photos if p.filename]
    if len(valid_photos) < 3:
        return HTMLResponse(
            "<script>alert('Tafadhali pakia picha zisizopungua 3 (Nje, Chumba, na Mandhari)!'); window.history.back();</script>",
            status_code=400,
        )

    uploaded_urls: list[str] = []
    for photo in valid_photos[:8]:
        up = cloudinary.uploader.upload(photo.file, folder="gophigo_stays", resource_type="image")
        if up.get("secure_url"):
            uploaded_urls.append(up["secure_url"])

    if len(uploaded_urls) < 3:
        return HTMLResponse(
            "<script>alert('Imeshindwa kupakia angalau picha 3. Jaribu tena.'); window.history.back();</script>",
            status_code=500,
        )

    region_names = {"DAR": "Dar es Salaam", "MWZ": "Mwanza", "ARU": "Arusha", "ZNZ": "Zanzibar", "KIG": "Kigoma"}
    clean_cat = "Apartment" if category == "Apartment" else "Hotel"

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/stays", status_code=303)

        author.payout_method = payout_method.strip()
        author.payout_account = payout_account.strip()
        author.payout_account_name = payout_account_name.strip().title()
        if not author.phone_number and payout_account.strip().startswith(("0", "255", "+255")):
            author.phone_number = payout_account.strip()
        session.add(author)

        prop = Product(
            author_id=author.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category=clean_cat,
            price=rate_per_night,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region_names.get(region_code, region_code),
            region_code=region_code,
            district=district.strip().title(),
            payout_method=payout_method.strip(),
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip().title(),
            product_code=f"STAY-{uuid.uuid4().hex[:6].upper()}",
            status="Draft",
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

@app.get("/author/restaurants", response_class=HTMLResponse)
def author_manage_restaurants(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/restaurants", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/restaurants", status_code=303)

        restaurants = session.exec(
            select(Product).where(Product.author_id == author.id, Product.category == "Restaurant")
        ).all()

        rows = ""
        for r in restaurants:
            menu_items = session.exec(select(RestaurantMenuItem).where(RestaurantMenuItem.product_id == r.id)).all()
            menu_summary = ", ".join([f"{m.item_name} (TZS {m.price:,.0f})" for m in menu_items]) or "Hakuna menyu"
            pics = json.loads(r.gallery_images or "[]")
            pay_info = f"{r.payout_method or '-'}: {r.payout_account or '-'}"
            st_color = "#27ae60" if r.status == "Approved" else "#e67e22"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="background:#d35400; color:white; padding:3px 8px; border-radius:4px; font-size:11px;">Restaurant</span>
                    <strong style="margin-left:6px;">{r.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d; margin-top:3px;">📸 Picha {len(pics)} • 💳 {pay_info}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{r.region or r.region_code} ({r.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-size:12.5px;">{menu_summary}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <div style="color:{st_color}; font-weight:bold; margin-bottom:6px;">{r.status}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <a href="/author/restaurants/edit/{r.id}" style="background:#2980b9; color:white; padding:5px 10px; border-radius:5px; text-decoration:none; font-size:11.5px; font-weight:bold;">✏️ Edit Mgahawa &amp; Menyu</a>
                        <form action="/author/restaurants/delete/{r.id}" method="POST" onsubmit="return confirm('Una uhakika unataka kufuta mgahawa huu?');" style="margin:0;">
                            <button type="submit" style="background:#e74c3c; color:white; border:none; padding:5px 9px; border-radius:5px; font-size:11.5px; font-weight:bold; cursor:pointer;">🗑️ Futa</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

        orders_rows = ""
        raw_orders = session.exec(
            select(Purchase)
            .where(Purchase.author_id == author.id, Purchase.format_bought == "Restaurant")
            .order_by(Purchase.id.desc())
        ).all()

        for o in raw_orders[:30]:
            extra = session.execute(
                text("SELECT fulfillment_type, vehicle_type, delivery_address, order_details, rider_name, rider_phone, delivery_status, delivery_fare FROM purchase WHERE id = :pid"),
                {"pid": o.id},
            ).first()
            f_type = (extra[0] if extra else "Delivery") or "Delivery"
            v_type = (extra[1] if extra else "Bodaboda") or "Bodaboda"
            addr = (extra[2] if extra else "-") or "-"
            details = (extra[3] if extra else o.book_title) or o.book_title
            r_name = extra[4] if extra else None
            r_phone = extra[5] if extra else None
            d_status = (extra[6] if extra else "preparing") or "preparing"
            d_fare = float((extra[7] if extra else 0) or 0)

            adv_amt = round(float(o.partner_share or 0) * 0.25, 0)
            esc_amt = round(float(o.partner_share or 0) * 0.75, 0)

            if d_status == "delivered":
                action_cell = '<span style="color:#27ae60; font-weight:bold;">✅ Imefika (100% Imelipwa)</span>'
            elif r_phone:
                action_cell = (
                    f'<div style="font-size:12px;">🏍️ <strong>{r_name}</strong> ({v_type})<br>📞 {r_phone}</div>'
                    f'<a href="/track/{o.reference}" target="_blank" style="display:inline-block; margin-top:4px; background:#2980b9; color:white; padding:4px 8px; border-radius:5px; text-decoration:none; font-size:11px;">📍 Fuatilia GPS</a>'
                )
            else:
                action_cell = f"""
                <form action="/author/restaurants/dispatch/{o.id}" method="POST" style="display:grid; gap:5px; min-width:190px;">
                    <select name="vehicle_type" style="padding:5px; border:1px solid #ccc; border-radius:5px; font-size:12px;">
                        <option value="{v_type}">Chombo: {v_type}</option>
                        <option value="Bodaboda">🏍️ Bodaboda</option>
                        <option value="Bajaji">🛺 Bajaji</option>
                        <option value="Daladala">🚐 Daladala / Van</option>
                    </select>
                    <input type="text" name="rider_name" placeholder="Jina la Dereva" required style="padding:5px; border:1px solid #ccc; border-radius:5px; font-size:12px;">
                    <input type="tel" name="rider_phone" placeholder="Simu ya Dereva (07...)" required style="padding:5px; border:1px solid #ccc; border-radius:5px; font-size:12px;">
                    <button type="submit" style="background:#27ae60; color:white; border:none; padding:6px; border-radius:5px; font-weight:bold; cursor:pointer; font-size:11.5px;">🚀 Kabidhi Dereva &amp; Tuma GPS</button>
                </form>
                """

            orders_rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <strong>#{o.reference}</strong><br>
                    <small style="color:#7f8c8d;">{f_type} • {addr}</small>
                    <div style="font-size:12px; margin-top:3px;">{details}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-size:12.5px;">
                    Advance (25%): <strong style="color:#27ae60;">TZS {adv_amt:,.0f}</strong><br>
                    Escrow (75%): <strong>TZS {esc_amt:,.0f}</strong><br>
                    Nauli Dereva: TZS {d_fare:,.0f}
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{action_cell}</td>
            </tr>
            """

        saved_phone = author.payout_account or author.phone_number or ""
        saved_name = author.payout_account_name or author.fullname or ""

    region_options = "".join(
        f'<option value="{reg}" {"selected" if reg == "Dar es Salaam" else ""}>{reg}</option>'
        for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
    )
    default_districts = "".join(
        f'<option value="{d}">{d}</option>'
        for d in TZ_REGIONS_DISTRICTS.get("Dar es Salaam", [])
    )
    regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Sajili Mgahawa Wako — Gophigo</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:980px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <h2 style="margin:0 0 6px; color:#2c3e50;">🍽️ Sajili Mgahawa Wako (Delivery, Take-Away &amp; Table Booking)</h2>
                <p style="color:#7f8c8d; font-size:13px; margin-top:0;">Unapokea <strong>25% Advance</strong> mara oda ikilipwa na <strong>75%</strong> mteja akipokea chakula (PIN ya tarakimu 4).</p>
                <form action="/author/restaurants/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px; margin-top:16px;">
                    <input type="text" name="title" placeholder="Jina la Mgahawa (mfano: Gophigo Kitchen)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="region" id="restRegionSelect" onchange="updateRestDistricts()" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        {region_options}
                    </select>
                    <select name="district" id="restDistrictSelect" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        {default_districts}
                    </select>
                    <input type="text" name="street_landmark" placeholder="Mtaa / Kata (mfano: Kasulu Mjini / Mjimwema)" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="tel" name="contact_phone" value="{saved_phone}" placeholder="Simu ya Mgahawa (Kwa Wateja)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">

                    <!-- MENYU YA LAZIMA WAKATI WA USAJILI (ANGALAU VYAKULA/VINYWAJI 3) -->
                    <div style="grid-column: 1 / -1; background:#fff8f1; padding:14px; border-radius:10px; border:1.5px solid #f39c12;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:10px;">
                            <div>
                                <strong style="font-size:14px; color:#d35400;">🍲 Menyu ya Mgahawa (LAZIMA — Weka Angalau Vyakula/Vinywaji 3):</strong>
                                <div style="font-size:12px; color:#7f8c8d;">Mfumo hautaruhusu kusajili mgahawa bila angalau vitu 3 kwenye menyu.</div>
                            </div>
                            <button type="button" onclick="addRegMenuRow()" style="background:#2c3e50; color:#f1c40f; border:none; padding:7px 12px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:12px;">
                                + Ongeza Mstari
                            </button>
                        </div>
                        <div id="regMenuContainer" style="display:grid; gap:8px;">
                            <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                                <input type="text" name="menu_names" placeholder="1. Chakula / Kinywaji (Lazima)" required style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                <select name="menu_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                    <option value="Main Dish">Chakula Kikuu</option>
                                    <option value="Nyama & Bites">Nyama &amp; Bites</option>
                                    <option value="Breakfast">Supu / Breakfast</option>
                                    <option value="Drinks">Vinywaji</option>
                                </select>
                                <input type="number" name="menu_prices" placeholder="Bei TZS" min="500" required style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            </div>
                            <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                                <input type="text" name="menu_names" placeholder="2. Chakula / Kinywaji (Lazima)" required style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                <select name="menu_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                    <option value="Main Dish">Chakula Kikuu</option>
                                    <option value="Nyama & Bites">Nyama &amp; Bites</option>
                                    <option value="Breakfast">Supu / Breakfast</option>
                                    <option value="Drinks">Vinywaji</option>
                                </select>
                                <input type="number" name="menu_prices" placeholder="Bei TZS" min="500" required style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            </div>
                            <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                                <input type="text" name="menu_names" placeholder="3. Chakula / Kinywaji (Lazima)" required style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                <select name="menu_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                    <option value="Drinks">Vinywaji</option>
                                    <option value="Main Dish">Chakula Kikuu</option>
                                    <option value="Nyama & Bites">Nyama &amp; Bites</option>
                                    <option value="Breakfast">Supu / Breakfast</option>
                                </select>
                                <input type="number" name="menu_prices" placeholder="Bei TZS" min="500" required style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            </div>
                            <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                                <input type="text" name="menu_names" placeholder="4. Chakula / Kinywaji (Hiari)" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                <select name="menu_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                    <option value="Main Dish">Chakula Kikuu</option>
                                    <option value="Nyama & Bites">Nyama &amp; Bites</option>
                                    <option value="Breakfast">Supu / Breakfast</option>
                                    <option value="Drinks">Vinywaji</option>
                                </select>
                                <input type="number" name="menu_prices" placeholder="Bei TZS" min="500" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            </div>
                            <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                                <input type="text" name="menu_names" placeholder="5. Chakula / Kinywaji (Hiari)" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                <select name="menu_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                                    <option value="Drinks">Vinywaji</option>
                                    <option value="Main Dish">Chakula Kikuu</option>
                                    <option value="Nyama & Bites">Nyama &amp; Bites</option>
                                    <option value="Breakfast">Supu / Breakfast</option>
                                </select>
                                <input type="number" name="menu_prices" placeholder="Bei TZS" min="500" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            </div>
                        </div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#eef9f1; padding:12px; border-radius:8px; border:1px solid #b7e4c7; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                        <div>
                            <strong style="font-size:13px; color:#1b4332;">📍 Mahali Ulipo Mgahawa (GPS Kwa Ajili ya Kupima Nauli):</strong>
                            <div id="restGpsStatus" style="font-size:12px; color:#2d6a4f;">Bonyeza kitufe kupima eneo la mgahawa wako</div>
                        </div>
                        <input type="hidden" name="latitude" id="restLatInput">
                        <input type="hidden" name="longitude" id="restLngInput">
                        <button type="button" onclick="captureRestGps()" style="background:#2d6a4f; color:white; border:none; padding:9px 14px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:12.5px;">
                            📍 Chukua GPS ya Mgahawa
                        </button>
                    </div>

                    <div style="grid-column: 1 / -1; background:#f8f9fa; padding:12px; border-radius:8px; border:1px solid #e1e8ed;">
                        <strong style="font-size:13px; color:#2c3e50; display:block; margin-bottom:8px;">💳 Taarifa za Kupokea Malipo (Lipa Namba, Simu au Benki):</strong>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select name="payout_method" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                                <optgroup label="🏪 Lipa Namba (Merchant Till / TANQR)">
                                    <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                                    <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas (Tigo)</option>
                                    <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                                    <option value="Lipa Namba - Halopesa">Lipa Namba - Halopesa</option>
                                    <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                                </optgroup>
                                <optgroup label="📱 Namba ya Simu ya Kawaida">
                                    <option value="Simu - M-Pesa">Simu - Vodacom M-Pesa</option>
                                    <option value="Simu - Mixx by Yas">Simu - Mixx by Yas</option>
                                    <option value="Simu - Airtel Money">Simu - Airtel Money</option>
                                    <option value="Simu - Halopesa">Simu - Halopesa</option>
                                </optgroup>
                                <optgroup label="🏦 Akaunti ya Benki">
                                    <option value="Benki - CRDB">Benki - CRDB</option>
                                    <option value="Benki - NMB">Benki - NMB</option>
                                    <option value="Benki - NBC">Benki - NBC</option>
                                    <option value="Benki - TCB">Benki - TCB</option>
                                </optgroup>
                            </select>
                            <input type="text" name="payout_account" value="{saved_phone}" placeholder="Weka Lipa Namba, Simu au Akaunti" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                            <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Lipa Namba / Mpokeaji" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#fffaf5; padding:14px; border-radius:8px; border:1.5px dashed #e67e22;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <label style="font-size:13px; font-weight:bold; color:#2c3e50;">
                                📸 Picha za Mgahawa &amp; Vyakula (Angalau 3):
                            </label>
                            <span id="restCounterBadge" style="background:#e74c3c; color:white; padding:4px 10px; border-radius:12px; font-size:12px; font-weight:bold;">
                                Picha zilizochaguliwa: 0 (Zinahitajika 3+)
                            </span>
                        </div>
                        <input type="file" id="restHiddenPhotos" name="photos" accept="image/*" multiple style="display:none;">
                        <input type="file" id="restPickerBtn" accept="image/*" multiple style="display:none;">
                        <button type="button" onclick="document.getElementById('restPickerBtn').click()" style="background:#e67e22; color:white; border:none; padding:9px 16px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:13px;">
                            + Chagua / Ongeza Picha (Moja moja au Nyingi)
                        </button>
                        <div id="restPreviewGrid" style="display:flex; flex-wrap:wrap; gap:10px; margin-top:12px;"></div>
                    </div>
                    <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px;">
                        <input type="checkbox" id="acceptRestTerms" name="accept_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                        <label for="acceptRestTerms" style="font-size:12.5px; color:#78350f; line-height:1.5; cursor:pointer;">
                            <strong>Mkataba &amp; Uwajibikaji (Terms &amp; Conditions):</strong> Ninakubali Vigezo na Masharti ya <strong>GOPHIGO</strong>. Ninathibitisha kuwa taarifa, bei, na picha nilizopakia ni sahihi, na nitawajibika kikamilifu kwa hasara, ucheleweshaji, au kasoro yoyote itakayosababishwa na upande wangu kwa mteja.
                        </label>
                    </div>
                    
                    <button type="submit" id="saveRestSubmitBtn" style="background:#2ecc71; color:white; border:none; padding:13px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1; font-size:15px;">
                        Hifadhi Mgahawa &amp; Menyu Yangu
                    </button>
                </form>
            </div>

            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto; margin-bottom:20px;">
                <h3 style="margin-top:0; color:#2c3e50;">Migahawa Yako Iliyosajiliwa</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Mgahawa</th>
                            <th style="padding:10px;">Mahali</th>
                            <th style="padding:10px;">Menyu ya Vyakula</th>
                            <th style="padding:10px;">Hali &amp; Hariri</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center; color:#7f8c8d;">Bado hujasajili mgahawa wowote.</td></tr>'}</tbody>
                </table>
            </div>

            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h3 style="margin-top:0; color:#2c3e50;">🛵 Oda za Wateja &amp; Kukabidhi Madereva (Bodaboda / Bajaji / Daladala)</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Oda &amp; Maelezo</th>
                            <th style="padding:10px;">Mgao (25% / 75%)</th>
                            <th style="padding:10px;">Dereva &amp; Tracking</th>
                        </tr>
                    </thead>
                    <tbody>{orders_rows or '<tr><td colspan="3" style="padding:18px; text-align:center; color:#7f8c8d;">Bado hakuna oda ya chakula.</td></tr>'}</tbody>
                </table>
            </div>
        </div>

        <script>
        const TZ_DATA = {regions_json};
        function updateRestDistricts() {{
            const reg = document.getElementById('restRegionSelect').value;
            const distSel = document.getElementById('restDistrictSelect');
            distSel.innerHTML = '';
            (TZ_DATA[reg] || []).forEach(function(d) {{
                const opt = document.createElement('option');
                opt.value = d;
                opt.textContent = d;
                distSel.appendChild(opt);
            }});
        }}

        function addRegMenuRow() {{
            const box = document.getElementById('regMenuContainer');
            const idx = box.children.length + 1;
            const row = document.createElement('div');
            row.style.cssText = 'display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;';
            row.innerHTML =
                '<input type="text" name="menu_names" placeholder="' + idx + '. Chakula / Kinywaji" style="padding:9px; border:1px solid #ccc; border-radius:6px;">' +
                '<select name="menu_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;"><option value="Main Dish">Chakula Kikuu</option><option value="Nyama & Bites">Nyama &amp; Bites</option><option value="Breakfast">Supu / Breakfast</option><option value="Drinks">Vinywaji</option></select>' +
                '<input type="number" name="menu_prices" placeholder="Bei TZS" min="500" style="padding:9px; border:1px solid #ccc; border-radius:6px;">';
            box.appendChild(row);
        }}

        function captureRestGps() {{
            const st = document.getElementById('restGpsStatus');
            if (!navigator.geolocation) {{
                st.textContent = 'Kivinjari hakina GPS.';
                return;
            }}
            st.textContent = 'Inatafuta GPS...';
            navigator.geolocation.getCurrentPosition(function(pos) {{
                document.getElementById('restLatInput').value = pos.coords.latitude.toFixed(6);
                document.getElementById('restLngInput').value = pos.coords.longitude.toFixed(6);
                st.textContent = '✅ GPS Imepatikana: ' + pos.coords.latitude.toFixed(5) + ', ' + pos.coords.longitude.toFixed(5);
            }}, function() {{
                st.textContent = '⚠️ Imeshindwa kupata GPS. Ruhusu Location kwenye simu/kompyuta.';
            }});
        }}

        (function() {{
            const picker = document.getElementById('restPickerBtn');
            const hiddenInput = document.getElementById('restHiddenPhotos');
            const grid = document.getElementById('restPreviewGrid');
            const badge = document.getElementById('restCounterBadge');
            let storedFiles = [];

            function syncAndRender() {{
                const dt = new DataTransfer();
                storedFiles.forEach(function(f) {{ dt.items.add(f); }});
                hiddenInput.files = dt.files;

                const count = storedFiles.length;
                if (count >= 3) {{
                    badge.style.background = '#27ae60';
                    badge.textContent = '✅ Picha zilizochaguliwa: ' + count + ' (Tayari kuhifadhi!)';
                }} else {{
                    badge.style.background = '#e74c3c';
                    badge.textContent = 'Picha zilizochaguliwa: ' + count + ' (Bado ' + (3 - count) + ' kufika 3)';
                }}

                grid.innerHTML = '';
                storedFiles.forEach(function(file, idx) {{
                    const url = URL.createObjectURL(file);
                    const card = document.createElement('div');
                    card.style.cssText = 'position:relative; width:88px; height:88px; border-radius:8px; overflow:hidden; border:1px solid #cbd5e1; background:white;';
                    card.innerHTML =
                        '<img src="' + url + '" style="width:100%; height:100%; object-fit:cover;">' +
                        '<span style="position:absolute; bottom:2px; left:4px; background:rgba(0,0,0,0.65); color:white; font-size:10px; padding:1px 5px; border-radius:4px;">#' + (idx + 1) + '</span>' +
                        '<button type="button" style="position:absolute; top:2px; right:2px; background:#e74c3c; color:white; border:none; width:20px; height:20px; border-radius:50%; font-size:11px; cursor:pointer; line-height:1;">✕</button>';
                    card.querySelector('button').onclick = function() {{
                        storedFiles.splice(idx, 1);
                        syncAndRender();
                    }};
                    grid.appendChild(card);
                }});
            }}

            picker.addEventListener('change', function() {{
                Array.from(picker.files).forEach(function(file) {{
                    if (storedFiles.length < 8) {{
                        storedFiles.push(file);
                    }}
                }});
                picker.value = '';
                syncAndRender();
            }});
        }})();
        </script>
        {FOOTER}
    </body>
    </html>
    """
@app.get("/author/restaurants/template.xlsx")
def download_restaurant_excel_template():
    xml_content = """<?xml version="1.0"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Worksheet ss:Name="Menyu_Mgahawa">
  <Table>
   <Row>
    <Cell><Data ss:Type="String">Jina_la_Chakula_Kinywaji</Data></Cell>
    <Cell><Data ss:Type="String">Kundi</Data></Cell>
    <Cell><Data ss:Type="String">Bei_TZS</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">Pilau Nyama</Data></Cell>
    <Cell><Data ss:Type="String">Main Dish</Data></Cell>
    <Cell><Data ss:Type="Number">6500</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">Mishkaki 3</Data></Cell>
    <Cell><Data ss:Type="String">Nyama &amp; Bites</Data></Cell>
    <Cell><Data ss:Type="Number">4500</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">Maji ya Chupa 1.5L</Data></Cell>
    <Cell><Data ss:Type="String">Drinks</Data></Cell>
    <Cell><Data ss:Type="Number">1500</Data></Cell>
   </Row>
  </Table>
 </Worksheet>
</Workbook>"""
    return Response(
        content=xml_content.strip(),
        media_type="application/vnd.ms-excel",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Restaurant_Menu_Form.xls"},
    )
    
@app.get("/author/restaurants/template.csv")
def download_restaurant_csv_template():
    csv_content = (
        "Jina_la_Chakula_Kinywaji,Kundi,Bei_TZS\n"
        "Pilau Nyama,Main Dish,6500\n"
        "Mishkaki 3,Nyama & Bites,4500\n"
        "Maji ya Chupa 1.5L,Drinks,1500\n"
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Restaurant_Menu_Template.csv"},
    )
    
return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Edit {rest.title} — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:860px; margin:25px auto; padding:0 15px;">
            {banner}
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
                    <h2 style="margin:0;">✏️ Hariri Taarifa za Mgahawa: {str(rest.title).replace("<", "&lt;")}</h2>
                    <a href="/author/restaurants" style="color:#2980b9; font-weight:bold; text-decoration:none; font-size:13px;">← Rudi Nyuma</a>
                </div>

                <form action="/author/restaurants/edit/{rest.id}" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px;">
                    <div><label style="font-size:12px; font-weight:bold;">Jina la Mgahawa:</label><input type="text" name="title" value="{str(rest.title).replace('"', '&quot;')}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Mkoa:</label><select name="region" id="editRegSel" onchange="loadEditRestDists()" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px;">{region_opts}</select></div>
                    <div><label style="font-size:12px; font-weight:bold;">Wilaya:</label><select name="district" id="editDistSel" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px;">{dist_opts}</select></div>
                    <div><label style="font-size:12px; font-weight:bold;">Simu ya Mgahawa:</label><input type="tel" name="contact_phone" value="{c_phone}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Njia ya Malipo:</label><input type="text" name="payout_method" value="{rest.payout_method or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Lipa Namba / Akaunti:</label><input type="text" name="payout_account" value="{rest.payout_account or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Jina la Mpokeaji:</label><input type="text" name="payout_account_name" value="{rest.payout_account_name or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Ongeza Picha Mpya (Hiari):</label><input type="file" name="new_photos" accept="image/*" multiple style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <button type="submit" style="grid-column:1 / -1; background:#27ae60; color:white; border:none; padding:12px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:15px;">💾 Hifadhi Mabadiliko ya Mgahawa</button>
                </form>
            </div>

            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">🍲 Simamia Menyu ya {str(rest.title).replace("<", "&lt;")}</h3>

                <!-- Standardised Excel / CSV Form kwa Menyu ya Mgahawa (NJE YA fomu nyingine) -->
                <div style="background:#fffbeb; border:1.5px dashed #d97706; padding:14px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:16px;">
                    <div>
                        <strong style="font-size:13px; color:#92400e;">📋 Pakia Menyu Nyingi kwa Excel / CSV (Bila Picha Kwanza):</strong>
                        <div style="font-size:12px; color:#78350f;">Pakua fomu, ijaze, pakia hapa, kisha tumia kitufe cha <strong>📷 Picha</strong> kwenye kila chakula/kinywaji.</div>
                        <div style="margin-top:6px; display:flex; gap:8px; flex-wrap:wrap;">
                            <a href="/author/restaurants/template.xlsx" style="background:#0f172a; color:#facc15; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua Excel (.xls)</a>
                            <a href="/author/restaurants/template.csv" style="background:#334155; color:white; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua CSV</a>
                        </div>
                    </div>
                    <form action="/author/restaurants/upload-file/{rest.id}" method="POST" enctype="multipart/form-data" style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:0;">
                        <input type="file" name="sheet_file" accept=".xls,.csv,.txt" required style="background:white; padding:6px; border:1px solid #cbd5e1; border-radius:6px; font-size:12.5px;">
                        <button type="submit" style="background:#d97706; color:white; border:none; padding:9px 15px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12.5px;">⬆️ Pakia Fomu ya Menyu</button>
                    </form>
                </div>

                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px; margin-bottom:18px;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:8px;">Chakula / Kinywaji</th><th style="padding:8px;">Kundi</th><th style="padding:8px;">Bei</th><th style="padding:8px;">Picha</th><th style="padding:8px;">Ondoa</th></tr></thead>
                    <tbody>{existing_menu_rows or '<tr><td colspan="5" style="padding:12px; color:#7f8c8d;">Hakuna menyu bado.</td></tr>'}</tbody>
                </table>

                <h4 style="margin:0 0 8px; color:#d35400;">+ Ongeza Vyakula / Vinywaji Vipya Kwenye Menyu</h4>
                <form action="/author/restaurants/add-menu" method="POST">
                    <input type="hidden" name="product_id" value="{rest.id}">
                    <div id="editMenuRows" style="display:grid; gap:8px; margin-bottom:10px;">
                        <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                            <input type="text" name="item_names" placeholder="Jina la Chakula / Kinywaji" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            <select name="category_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;"><option value="Main Dish">Chakula Kikuu</option><option value="Nyama & Bites">Nyama &amp; Bites</option><option value="Breakfast">Supu / Breakfast</option><option value="Drinks">Vinywaji</option></select>
                            <input type="number" name="prices" placeholder="Bei TZS" min="500" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>
                    <button type="submit" style="background:#e67e22; color:white; border:none; padding:11px 18px; border-radius:6px; font-weight:bold; cursor:pointer;">+ Hifadhi Kwenye Menyu</button>
                </form>
            </div>
        </div>
        <script>
        const EDIT_TZ = {regions_json};
        function loadEditRestDists() {{
            const reg = document.getElementById('editRegSel').value;
            const dSel = document.getElementById('editDistSel');
            dSel.innerHTML = '';
            (EDIT_TZ[reg] || []).forEach(d => {{
                const o = document.createElement('option');
                o.value = d; o.textContent = d;
                dSel.appendChild(o);
            }});
        }}

        async function uploadMenuItemPhoto(itemId, input) {{
            if (!input.files || !input.files.length) return;
            const st = document.getElementById('menustatus-' + itemId);
            if (st) st.textContent = '⏳ Inapakia...';
            const fd = new FormData();
            fd.append('item_photo', input.files[0]);
            try {{
                const res = await fetch('/author/restaurants/menu-photo-ajax/' + itemId, {{
                    method: 'POST',
                    body: fd
                }});
                const data = await res.json();
                if (data.ok) {{
                    if (st) st.textContent = '✅ Imepanda';
                }} else {{
                    if (st) st.textContent = '❌ Imeshindwa';
                }}
            }} catch (e) {{
                if (st) st.textContent = '❌ Tatizo la mtandao';
            }}
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/author/restaurants/upload-file/{product_id}")
async def author_upload_restaurant_menu_csv(request: Request, product_id: int, sheet_file: UploadFile = File(...)):
    import csv
    import io
    from urllib.parse import quote
    import xml.etree.ElementTree as ET

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    raw_bytes = await sheet_file.read()
    text_data = raw_bytes.decode("utf-8-sig", errors="ignore").strip()
    rows_to_process = []

    if text_data.startswith("<?xml") or "<Workbook" in text_data[:400]:
        try:
            root = ET.fromstring(text_data)
            ns = {"ss": "urn:schemas-microsoft-com:office:spreadsheet"}
            for idx_r, row_el in enumerate(root.findall(".//ss:Worksheet/ss:Table/ss:Row", ns)):
                cells_vals = []
                for cell_el in row_el.findall("ss:Cell", ns):
                    data_el = cell_el.find("ss:Data", ns)
                    cells_vals.append((data_el.text or "").strip() if data_el is not None else "")
                if not any(cells_vals):
                    continue
                if idx_r == 0 and any(k in "".join(cells_vals).lower() for k in ("chakula", "menu", "name", "bei", "price")):
                    continue
                rows_to_process.append(cells_vals)
        except Exception as xml_err:
            print("Restaurant Excel XML parse error:", xml_err)

    if not rows_to_process:
        lines = [ln for ln in text_data.splitlines() if ln.strip()]
        if lines and lines[0].lower().startswith("sep="):
            lines = lines[1:]
        delim = ";" if ("\n".join(lines[:5])).count(";") > ("\n".join(lines[:5])).count(",") else ","
        for idx_r, r in enumerate(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)):
            if idx_r == 0 and any(k in "".join(r).lower() for k in ("chakula", "menu", "name", "bei", "price")):
                continue
            rows_to_process.append(r)

    created = 0
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        rest = session.get(Product, product_id)
        if not author or not rest or rest.author_id != author.id or rest.category != "Restaurant":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        for r in rows_to_process:
            if not r or len(r) < 2:
                continue
            name_v = str(r[0] or "").strip()
            tag_v = str(r[1] if len(r) > 2 else "Main Dish").strip() or "Main Dish"
            price_s = str(r[2] if len(r) > 2 else r[1]).replace(",", "").replace("TZS", "").replace("tzs", "").strip()

            if not name_v or not price_s:
                continue
            try:
                p_val = float(price_s)
                if p_val <= 0:
                    continue
            except ValueError:
                continue

            session.add(
                RestaurantMenuItem(
                    product_id=rest.id,
                    item_name=name_v,
                    category_tag=tag_v,
                    price=p_val,
                    is_available=True,
                )
            )
            created += 1

        session.commit()

    return RedirectResponse(
        url=f"/author/restaurants/edit/{product_id}?msg={quote(f'Vipengele {created} vya menyu vimepakiwa! Sasa pakia picha moja moja kwa kila chakula/kinywaji.')}",
        status_code=303,
    )

@app.post("/author/restaurants/menu-photo-ajax/{item_id}")
def author_upload_menu_item_photo_ajax(request: Request, item_id: int, item_photo: UploadFile = File(...)):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=401)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        m = session.get(RestaurantMenuItem, item_id)
        if not author or not m:
            return JSONResponse({"ok": False, "error": "Not found"}, status_code=404)
        rest = session.get(Product, m.product_id)
        if not rest or rest.author_id != author.id:
            return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=403)

        up = cloudinary.uploader.upload(
            item_photo.file,
            folder="gophigo_restaurant_menu",
            resource_type="image",
        )
        secure_url = up.get("secure_url")
        if secure_url:
            cur_pics = json.loads(rest.gallery_images or "[]")
            if secure_url not in cur_pics:
                cur_pics.append(secure_url)
                rest.gallery_images = json.dumps(cur_pics)
                session.add(rest)
                session.commit()
            return JSONResponse({"ok": True, "image_url": secure_url})

    return JSONResponse({"ok": False, "error": "Upload failed"}, status_code=500)
@app.get("/author/showroom", response_class=HTMLResponse)
def author_manage_showroom(request: Request, msg: str = "", err: str = ""):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/showroom", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/showroom", status_code=303)

        cars = session.exec(
            select(Product)
            .where(Product.author_id == author.id, Product.category == "Car")
            .order_by(Product.id.desc())
        ).all()

        rows = ""
        for c in cars:
            meta = session.execute(
                text("SELECT car_make, car_model, car_year, car_condition, transmission, fuel_type, mileage_km FROM product WHERE id = :pid"),
                {"pid": c.id},
            ).first()
            make = (meta[0] if meta else "") or ""
            model = (meta[1] if meta else "") or ""
            yr = meta[2] if (meta and meta[2]) else "-"
            cond = (meta[3] if meta else "Used") or "Used"
            trans = (meta[4] if meta else "Automatic") or "Automatic"
            fuel = (meta[5] if meta else "Petrol") or "Petrol"
            km = int((meta[6] if meta else 0) or 0)

            pics = json.loads(c.gallery_images or "[]") or ([c.cover_image] if c.cover_image else [])
            st_color = "#16a34a" if c.status == "Approved" else ("#dc2626" if c.status == "Rejected" else "#d97706")
            rows += f"""
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:10px;">
                    <strong>{str(c.title).replace("<", "&lt;")}</strong><br>
                    <small style="color:#64748b;">{make} {model} ({yr}) • {cond} • {trans} • {fuel} • {km:,} km • 📸 <span id="carpiccount-{c.id}">{len(pics)}</span></small><br>
                    <input type="file" id="carphoto-{c.id}" accept="image/*" capture="environment" style="display:none;" onchange="uploadShowroomPhoto({c.id}, this)">
                    <button type="button" onclick="document.getElementById('carphoto-{c.id}').click()" style="margin-top:6px; background:#0f172a; color:#facc15; border:none; padding:5px 10px; border-radius:6px; font-weight:700; cursor:pointer; font-size:11.5px;">📷 Pakia Picha</button>
                    <span id="carphotostatus-{c.id}" style="font-size:11px; color:#16a34a; font-weight:700; margin-left:6px;"></span>
                </td>
                <td style="padding:10px;">{c.region or '-'} ({c.district or '-'})</td>
                <td style="padding:10px; font-weight:800; color:#16a34a;">TZS {float(c.price or 0):,.0f}</td>
                <td style="padding:10px;">
                    <span style="color:{st_color}; font-weight:800;">{c.status}</span><br>
                    <a href="/showroom/{c.id}" target="_blank" style="font-size:12px; color:#2563eb; text-decoration:none; font-weight:700;">👁️ Angalia Gari</a>
                </td>
            </tr>
            """

        saved_phone = str(author.payout_account or author.phone_number or "").replace('"', "&quot;")
        saved_name = str(author.payout_account_name or author.fullname or "").replace('"', "&quot;")

    region_options = "".join(
        f'<option value="{reg}" {"selected" if reg == "Dar es Salaam" else ""}>{reg}</option>'
        for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
    )
    default_districts = "".join(
        f'<option value="{d}">{d}</option>'
        for d in TZ_REGIONS_DISTRICTS.get("Dar es Salaam", [])
    )
    regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Showroom &amp; Magari — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {get_navbar(request)}
    <div style="max-width:980px; margin:28px auto; padding:0 15px;">
        {banner}
        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px;">
            <h2 style="margin:0 0 6px; color:#0f172a;">🚗 Sajili Gari / Showroom Yako</h2>
            <p style="margin:0 0 16px; color:#64748b; font-size:13px;">Weka taarifa kamili za gari, bei, na picha zisizopungua 3 (Nje, Ndani, Injini/Nyuma).</p>

            <!-- Standardised Excel / CSV Form kwa Showroom (NJE YA add form) -->
            <div style="background:#eff6ff; border:1.5px dashed #2563eb; padding:14px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:18px;">
                <div>
                    <strong style="font-size:13px; color:#1e3a8a;">📋 Pakia Magari Mengi (Bila Picha Kwanza):</strong>
                    <div style="font-size:12px; color:#334155;">Pakua fomu, jaza magari yako, pakia hapa, kisha tumia kitufe cha <strong>📷 Pakia Picha</strong> kwenye orodha ya chini.</div>
                    <div style="margin-top:6px; display:flex; gap:8px; flex-wrap:wrap;">
                        <a href="/author/showroom/template.xlsx" style="background:#0f172a; color:#facc15; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua Excel (.xls)</a>
                        <a href="/author/showroom/template.csv" style="background:#334155; color:white; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua CSV</a>
                    </div>
                </div>
                <form action="/author/showroom/upload-file" method="POST" enctype="multipart/form-data" style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:0;">
                    <input type="file" name="sheet_file" accept=".xls,.csv,.txt" required style="background:white; padding:6px; border:1px solid #cbd5e1; border-radius:6px; font-size:12.5px;">
                    <button type="submit" style="background:#2563eb; color:white; border:none; padding:9px 15px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12.5px;">⬆️ Pakia Fomu ya Magari</button>
                </form>
            </div>

            <form action="/author/showroom/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px;">
                <input type="text" name="title" placeholder="Kichwa cha Tangazo (mfano: Toyota Harrier 2018)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <input type="text" name="car_make" placeholder="Kampuni / Make (mfano: Toyota)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <input type="text" name="car_model" placeholder="Model (mfano: Harrier / Alphard)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <input type="number" name="car_year" placeholder="Mwaka (mfano: 2018)" min="1985" max="2027" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">

                <select name="car_condition" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    <option value="Used">Used (Limetumika)</option>
                    <option value="New">New / Brand New (Jipya)</option>
                    <option value="Foreign Used">Foreign Used (Toka Nje)</option>
                </select>
                <select name="transmission" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    <option value="Automatic">Automatic</option>
                    <option value="Manual">Manual</option>
                </select>
                <select name="fuel_type" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    <option value="Petrol">Petrol</option>
                    <option value="Diesel">Diesel</option>
                    <option value="Hybrid">Hybrid</option>
                    <option value="Electric">Electric</option>
                </select>
                <input type="number" name="mileage_km" placeholder="Kilomita (Km, mfano: 45000)" min="0" value="0" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">

                <select name="region" id="carRegSel" onchange="updateCarDists()" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    {region_options}
                </select>
                <select name="district" id="carDistSel" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    {default_districts}
                </select>
                <input type="number" name="price" placeholder="Bei ya Gari TZS (mfano: 28000000)" min="50000" step="1000" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">

                <div style="grid-column:1 / -1;">
                    <label style="display:block; font-size:12.5px; font-weight:700; margin-bottom:4px;">Maelezo ya Gari (Hali, Vibali, Usajili, n.k.)</label>
                    <textarea name="description" rows="2" placeholder="Elezea hali ya gari, vibali, usajili, au masharti ya malipo..." style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:7px; box-sizing:border-box;"></textarea>
                </div>

                <div style="grid-column:1 / -1; background:#f8fafc; padding:12px; border-radius:8px; border:1px solid #e2e8f0;">
                    <strong style="font-size:13px; color:#0f172a; display:block; margin-bottom:8px;">💳 Taarifa za Kupokea Malipo / Booking:</strong>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px;">
                        <select name="payout_method" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                            <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                            <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas</option>
                            <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                            <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                            <option value="Simu - M-Pesa">Simu - M-Pesa</option>
                            <option value="Benki - CRDB">Benki - CRDB</option>
                            <option value="Benki - NMB">Benki - NMB</option>
                        </select>
                        <input type="text" name="payout_account" value="{saved_phone}" placeholder="Lipa Namba / Simu / Akaunti" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                        <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Mpokeaji" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    </div>
                </div>

                <div style="grid-column:1 / -1; background:#eff6ff; padding:14px; border-radius:8px; border:1.5px dashed #2563eb;">
                    <label style="display:block; font-size:13px; font-weight:700; color:#1e3a8a; margin-bottom:6px;">
                        📸 Picha za Gari (Chagua Picha Angalau 3):
                    </label>
                    <input type="file" name="photos" accept="image/*" multiple required style="width:100%; padding:8px; background:white; border:1px solid #cbd5e1; border-radius:7px; box-sizing:border-box;">
                </div>

                <button type="submit" style="grid-column:1 / -1; background:#16a34a; color:white; border:none; padding:13px; border-radius:8px; font-weight:800; font-size:15px; cursor:pointer;">
                    🚀 Wasilisha Gari Kwenye Showroom
                </button>
            </form>
        </div>

        <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); overflow-x:auto;">
            <h3 style="margin:0 0 12px; color:#0f172a;">🚙 Magari Yako Kwenye Showroom</h3>
            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                <thead>
                    <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                        <th style="padding:10px;">Gari &amp; Sifa</th>
                        <th style="padding:10px;">Mahali</th>
                        <th style="padding:10px;">Bei</th>
                        <th style="padding:10px;">Hali</th>
                    </tr>
                </thead>
                <tbody>{rows or '<tr><td colspan="4" style="padding:18px; text-align:center; color:#64748b;">Bado hujasajili gari lolote.</td></tr>'}</tbody>
            </table>
        </div>
    </div>

    <script>
    const CAR_TZ_DATA = {regions_json};
    function updateCarDists() {{
        const reg = document.getElementById('carRegSel').value;
        const distSel = document.getElementById('carDistSel');
        distSel.innerHTML = '';
        (CAR_TZ_DATA[reg] || []).forEach(d => {{
            const opt = document.createElement('option');
            opt.value = d;
            opt.textContent = d;
            distSel.appendChild(opt);
        }});
    }}

    async function uploadShowroomPhoto(carId, input) {{
        if (!input.files || !input.files.length) return;
        const st = document.getElementById('carphotostatus-' + carId);
        const cntEl = document.getElementById('carpiccount-' + carId);
        if (st) st.textContent = '⏳ Inapakia...';
        const fd = new FormData();
        fd.append('car_photo', input.files[0]);
        try {{
            const res = await fetch('/author/showroom/photo-ajax/' + carId, {{
                method: 'POST',
                body: fd
            }});
            const data = await res.json();
            if (data.ok) {{
                if (st) st.textContent = '✅ Imepanda';
                if (cntEl && data.count) cntEl.textContent = data.count;
            }} else {{
                if (st) st.textContent = '❌ Imeshindwa';
            }}
        }} catch (e) {{
            if (st) st.textContent = '❌ Tatizo la mtandao';
        }}
    }}
    </script>
    {FOOTER}
</body>
</html>"""

@app.post("/author/showroom/add")
async def author_add_car(
    request: Request,
    title: str = Form(...),
    car_make: str = Form(...),
    car_model: str = Form(...),
    car_year: int = Form(...),
    car_condition: str = Form("Used"),
    transmission: str = Form("Automatic"),
    fuel_type: str = Form("Petrol"),
    mileage_km: int = Form(0),
    region: str = Form(...),
    district: str = Form(""),
    price: float = Form(...),
    description: str = Form(""),
    payout_method: str = Form(...),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    photos: list[UploadFile] = File(...),
):
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/showroom", status_code=303)

    valid_photos = [p for p in photos if p and p.filename]
    if len(valid_photos) < 3:
        return RedirectResponse(
            url=f"/author/showroom?err={quote('Tafadhali pakia picha zisizopungua 3 za gari.')}",
            status_code=303,
        )

    uploaded_urls: list[str] = []
    for photo in valid_photos[:8]:
        up = cloudinary.uploader.upload(photo.file, folder="gophigo_showroom", resource_type="image")
        if up.get("secure_url"):
            uploaded_urls.append(up["secure_url"])

    if len(uploaded_urls) < 3:
        return RedirectResponse(
            url=f"/author/showroom?err={quote('Imeshindwa kupakia angalau picha 3 za gari. Jaribu tena.')}",
            status_code=303,
        )

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/showroom", status_code=303)

        car = Product(
            author_id=author.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category="Car",
            price=float(price),
            description=(description or "").strip() or None,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region.strip(),
            region_code=region.strip()[:3].upper(),
            district=district.strip().title(),
            payout_method=payout_method.strip(),
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip().title(),
            product_code=f"CAR-{uuid.uuid4().hex[:6].upper()}",
            status="Pending Review",
        )
        session.add(car)
        session.commit()
        session.refresh(car)

        session.execute(
            text(
                "UPDATE product SET car_make = :mk, car_model = :md, car_year = :yr, "
                "car_condition = :cd, transmission = :tr, fuel_type = :fl, mileage_km = :km WHERE id = :pid"
            ),
            {
                "mk": car_make.strip(),
                "md": car_model.strip(),
                "yr": int(car_year),
                "cd": car_condition.strip(),
                "tr": transmission.strip(),
                "fl": fuel_type.strip(),
                "km": max(0, int(mileage_km or 0)),
                "pid": car.id,
            },
        )
        session.commit()

    return RedirectResponse(
        url=f"/author/showroom?msg={quote('Gari limewasilishwa kwenye Showroom na linasubiri uhakiki wa Admin.')}",
        status_code=303,
    )


@app.get("/showroom/{product_id}", response_class=HTMLResponse)
def view_showroom_car_page(request: Request, product_id: int):
    with Session(engine) as session:
        car = session.get(Product, product_id)
        if not car or car.category != "Car":
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Gari halikupatikana.</h2>{FOOTER}",
                status_code=404,
            )

        meta = session.execute(
            text("SELECT car_make, car_model, car_year, car_condition, transmission, fuel_type, mileage_km, contact_phone FROM product WHERE id = :pid"),
            {"pid": car.id},
        ).first()
        make = (meta[0] if meta else "") or "-"
        model = (meta[1] if meta else "") or "-"
        yr = meta[2] if (meta and meta[2]) else "-"
        cond = (meta[3] if meta else "Used") or "Used"
        trans = (meta[4] if meta else "Automatic") or "Automatic"
        fuel = (meta[5] if meta else "Petrol") or "Petrol"
        km = int((meta[6] if meta else 0) or 0)
        c_phone = (meta[7] if (meta and meta[7]) else car.payout_account) or ""

        pics = json.loads(car.gallery_images or "[]") or ([car.cover_image] if car.cover_image else [])
        gallery_html = "".join(
            f'<img src="{u}" style="width:100%; height:210px; object-fit:cover; border-radius:10px;">'
            for u in pics
        )
        desc_txt = (car.description or "").strip().replace("<", "&lt;").replace(">", "&gt;")
        wa_digits = _normalize_tz_phone(c_phone)

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{car.title} — Gophigo Showroom</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {get_navbar(request)}
    <div style="max-width:920px; margin:25px auto; padding:0 15px;">
        <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <div>
                    <span style="background:#0f172a; color:#facc15; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:800;">🚗 GOPHIGO SHOWROOM</span>
                    <h1 style="margin:8px 0 4px; font-size:24px;">{str(car.title).replace("<", "&lt;")}</h1>
                    <p style="margin:0; color:#64748b; font-size:13.5px;">📍 {car.district or ''}, {car.region or ''} • <strong style="color:#16a34a; font-size:16px;">TZS {float(car.price or 0):,.0f}</strong></p>
                </div>
                <div style="display:flex; gap:8px;">
                    <a href="tel:{c_phone}" style="background:#0f172a; color:white; padding:9px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:700;">📞 Piga Muuzaji</a>
                    <a href="https://wa.me/{wa_digits}?text=Habari%2C%20ninavutiwa%20na%20gari%20{car.title}" target="_blank" style="background:#25D366; color:white; padding:9px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:700;">💬 WhatsApp</a>
                </div>
            </div>

            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px; margin-top:14px;">
                {gallery_html}
            </div>

            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:10px; background:#f8fafc; padding:14px; border-radius:10px; margin-top:16px; border:1px solid #e2e8f0; font-size:13px;">
                <div><small style="color:#64748b; display:block;">Make / Model</small><strong>{make} {model}</strong></div>
                <div><small style="color:#64748b; display:block;">Mwaka</small><strong>{yr}</strong></div>
                <div><small style="color:#64748b; display:block;">Hali</small><strong>{cond}</strong></div>
                <div><small style="color:#64748b; display:block;">Gearbox</small><strong>{trans}</strong></div>
                <div><small style="color:#64748b; display:block;">Mafuta</small><strong>{fuel}</strong></div>
                <div><small style="color:#64748b; display:block;">Kilomita</small><strong>{km:,} km</strong></div>
            </div>

            <p style="margin:14px 0 0; font-size:13.5px; color:#334155; line-height:1.6;">{desc_txt or 'Wasiliana na muuzaji kwa ukaguzi wa gari na makubaliano ya malipo.'}</p>
        </div>

        <form action="/showroom/{car.id}/book" method="POST" style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
            <h3 style="margin-top:0;">📝 Weka Booking / Ombi la Ununuzi wa Gari</h3>
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-bottom:14px;">
                <input type="text" name="customer_name" placeholder="Jina Lako Kamili" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
                <input type="tel" name="phone_number" placeholder="Namba ya Simu (07...)" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
                <input type="date" name="viewing_date" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
            </div>
            <button type="submit" style="width:100%; background:#16a34a; color:white; border:none; padding:13px; border-radius:8px; font-weight:800; font-size:15px; cursor:pointer;">
                ✅ Wasilisha Booking / Ombi la Gari
            </button>
        </form>
    </div>
    {FOOTER}
</body>
</html>"""


@app.post("/showroom/{product_id}/book")
async def submit_showroom_booking(
    request: Request,
    product_id: int,
    customer_name: str = Form(...),
    phone_number: str = Form(...),
    viewing_date: str = Form(""),
):
    with Session(engine) as session:
        car = session.get(Product, product_id)
        if not car or car.category != "Car":
            return RedirectResponse("/", status_code=303)

        cust_email = get_signed_cookie(request, "customer_email")
        cust = session.exec(select(Customer).where(Customer.email == cust_email)).first() if cust_email else None
        if not cust:
            cust = session.exec(select(Customer)).first()
        if not cust:
            cust = Customer(
                fullname=customer_name.strip(),
                email=f"guest_{uuid.uuid4().hex[:6]}@gophigo.co.tz",
                password="guest_checkout_only",
            )
            session.add(cust)
            session.commit()
            session.refresh(cust)

        ref = f"CAR-{uuid.uuid4().hex[:6].upper()}"
        p = Purchase(
            customer_id=cust.id,
            author_id=car.author_id,
            book_title=f"{car.title} (Ukaguzi/Booking: {viewing_date or 'Haraka'})",
            format_bought="Car",
            phone_number=phone_number.strip(),
            region=car.region,
            reference=ref,
            status="pending",
            amount_paid=0.0,
            total_price=float(car.price or 0),
            balance_due=float(car.price or 0),
            check_in_date=viewing_date or None,
        )
        session.add(p)
        session.commit()

    return HTMLResponse(
        f"{get_navbar(request)}<div style='max-width:540px; margin:40px auto; background:white; padding:26px; border-radius:14px; text-align:center; box-shadow:0 3px 12px rgba(0,0,0,0.08);'>"
        f"<h2 style='color:#16a34a;'>🚗 Booking Yako Imepokelewa!</h2>"
        f"<p>Kumbukumbu: <strong>{ref}</strong> • Gari: <strong>{car.title}</strong></p>"
        f"<p style='color:#64748b; font-size:13.5px;'>Muuzaji atawasiliana nawe kupitia <strong>{phone_number}</strong> kwa ajili ya ukaguzi wa gari.</p>"
        f"<a href='/' style='display:inline-block; margin-top:12px; background:#0f172a; color:white; padding:10px 20px; border-radius:8px; text-decoration:none; font-weight:700;'>Rudi Sokoni</a></div>{FOOTER}"
    )


@app.get("/admin/showroom", response_class=HTMLResponse)
def admin_manage_showroom(request: Request, msg: str = "", err: str = ""):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        cars = session.exec(
            select(Product).where(Product.category == "Car").order_by(Product.id.desc())
        ).all()

        rows = ""
        for c in cars:
            pics = json.loads(c.gallery_images or "[]") or ([c.cover_image] if c.cover_image else [])
            thumbs = "".join(
                f'<a href="{u}" target="_blank"><img src="{u}" style="width:50px; height:42px; object-fit:cover; border-radius:5px; border:1px solid #cbd5e1;"></a>'
                for u in pics[:4]
            )
            st_val = getattr(c, "status", None) or "Pending Review"
            st_color = "#16a34a" if st_val == "Approved" else ("#dc2626" if st_val == "Rejected" else "#d97706")
            rows += f"""
            <tr style="border-bottom:1px solid #eee;">
                <td style="padding:10px;">
                    <strong>{str(c.title).replace("<", "&lt;")}</strong><br>
                    <small style="color:#64748b;">💳 {c.payout_method or '-'}: {c.payout_account or '-'}</small>
                    <div style="display:flex; gap:5px; margin-top:5px; flex-wrap:wrap;">{thumbs}</div>
                </td>
                <td style="padding:10px;">{c.region or '-'} ({c.district or '-'})</td>
                <td style="padding:10px; font-weight:800;">TZS {float(c.price or 0):,.0f}</td>
                <td style="padding:10px;">
                    <div style="color:{st_color}; font-weight:800; margin-bottom:6px;">{st_val}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <form method="post" action="/admin/showroom/approve/{c.id}" style="margin:0;">
                            <button type="submit" style="background:#16a34a; color:#fff; border:none; padding:6px 11px; border-radius:5px; cursor:pointer; font-size:12px; font-weight:700;">✓ Approve</button>
                        </form>
                        <form method="post" action="/admin/showroom/reject/{c.id}" style="margin:0;">
                            <button type="submit" style="background:#dc2626; color:#fff; border:none; padding:6px 11px; border-radius:5px; cursor:pointer; font-size:12px; font-weight:700;">✕ Reject</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return HTMLResponse(f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Admin — Showroom &amp; Magari</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
    {get_navbar(request)}
    <div style="max-width:1020px; margin:28px auto; padding:0 15px;">
        <div style="background:#fff; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,.06); overflow-x:auto;">
            <h2 style="margin:0 0 14px;">🚗 Simamia &amp; Approve Magari (Showroom)</h2>
            {banner}
            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                <thead>
                    <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                        <th style="padding:10px;">Gari &amp; Picha</th>
                        <th style="padding:10px;">Mahali</th>
                        <th style="padding:10px;">Bei</th>
                        <th style="padding:10px;">Hali &amp; Hatua</th>
                    </tr>
                </thead>
                <tbody>{rows or '<tr><td colspan="4" style="padding:18px; text-align:center; color:#64748b;">Hakuna gari lililowasilishwa bado.</td></tr>'}</tbody>
            </table>
        </div>
    </div>
    {FOOTER}
</body>
</html>""")


@app.post("/admin/showroom/approve/{product_id}")
def admin_approve_car(request: Request, product_id: int):
    from urllib.parse import quote
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        c = session.get(Product, product_id)
        if c and c.category == "Car":
            c.status = "Approved"
            session.add(c)
            session.commit()
            return RedirectResponse(url=f"/admin/showroom?msg={quote(f'Gari \"{c.title}\" limeidhinishwa!')}", status_code=303)
    return RedirectResponse(url="/admin/showroom", status_code=303)


@app.post("/admin/showroom/reject/{product_id}")
def admin_reject_car(request: Request, product_id: int):
    from urllib.parse import quote
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        c = session.get(Product, product_id)
        if c and c.category == "Car":
            c.status = "Rejected"
            session.add(c)
            session.commit()
            return RedirectResponse(url=f"/admin/showroom?err={quote(f'Gari \"{c.title}\" limekataliwa.')}", status_code=303)
    return RedirectResponse(url="/admin/showroom", status_code=303)
@app.get("/author/showroom/template.xlsx")
def download_showroom_excel_template():
    xml_content = """<?xml version="1.0"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Worksheet ss:Name="Magari_Showroom">
  <Table>
   <Row>
    <Cell><Data ss:Type="String">Kichwa</Data></Cell>
    <Cell><Data ss:Type="String">Make</Data></Cell>
    <Cell><Data ss:Type="String">Model</Data></Cell>
    <Cell><Data ss:Type="String">Mwaka</Data></Cell>
    <Cell><Data ss:Type="String">Hali</Data></Cell>
    <Cell><Data ss:Type="String">Gearbox</Data></Cell>
    <Cell><Data ss:Type="String">Mafuta</Data></Cell>
    <Cell><Data ss:Type="String">Km</Data></Cell>
    <Cell><Data ss:Type="String">Mkoa</Data></Cell>
    <Cell><Data ss:Type="String">Wilaya</Data></Cell>
    <Cell><Data ss:Type="String">Bei_TZS</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">Toyota Harrier 2018</Data></Cell>
    <Cell><Data ss:Type="String">Toyota</Data></Cell>
    <Cell><Data ss:Type="String">Harrier</Data></Cell>
    <Cell><Data ss:Type="Number">2018</Data></Cell>
    <Cell><Data ss:Type="String">Foreign Used</Data></Cell>
    <Cell><Data ss:Type="String">Automatic</Data></Cell>
    <Cell><Data ss:Type="String">Petrol</Data></Cell>
    <Cell><Data ss:Type="Number">48000</Data></Cell>
    <Cell><Data ss:Type="String">Dar es Salaam</Data></Cell>
    <Cell><Data ss:Type="String">Kigamboni</Data></Cell>
    <Cell><Data ss:Type="Number">28500000</Data></Cell>
   </Row>
  </Table>
 </Worksheet>
</Workbook>"""
    return Response(
        content=xml_content.strip(),
        media_type="application/vnd.ms-excel",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Showroom_Custom_Form.xls"},
    )

@app.post("/author/showroom/upload-file")
async def author_upload_showroom_csv(request: Request, sheet_file: UploadFile = File(...)):
    import csv
    import io
    from urllib.parse import quote
    import xml.etree.ElementTree as ET

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    raw_bytes = await sheet_file.read()
    text_data = raw_bytes.decode("utf-8-sig", errors="ignore").strip()
    rows_to_process = []

    if text_data.startswith("<?xml") or "<Workbook" in text_data[:400]:
        try:
            root = ET.fromstring(text_data)
            ns = {"ss": "urn:schemas-microsoft-com:office:spreadsheet"}
            for idx_r, row_el in enumerate(root.findall(".//ss:Worksheet/ss:Table/ss:Row", ns)):
                cells_vals = []
                for cell_el in row_el.findall("ss:Cell", ns):
                    data_el = cell_el.find("ss:Data", ns)
                    cells_vals.append((data_el.text or "").strip() if data_el is not None else "")
                if not any(cells_vals):
                    continue
                if idx_r == 0 and any(k in "".join(cells_vals).lower() for k in ("make", "model", "mwaka", "bei", "price", "kichwa")):
                    continue
                rows_to_process.append(cells_vals)
        except Exception as xml_err:
            print("Showroom Excel XML parse error:", xml_err)

    if not rows_to_process:
        lines = [ln for ln in text_data.splitlines() if ln.strip()]
        if lines and lines[0].lower().startswith("sep="):
            lines = lines[1:]
        delim = ";" if ("\n".join(lines[:5])).count(";") > ("\n".join(lines[:5])).count(",") else ","
        for idx_r, r in enumerate(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)):
            if idx_r == 0 and any(k in "".join(r).lower() for k in ("make", "model", "mwaka", "bei", "price", "kichwa")):
                continue
            rows_to_process.append(r)

    created = 0
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        for r in rows_to_process:
            if not r or len(r) < 10:
                continue

            title_v = str(r[0] or "").strip()
            make_v = str(r[1] or "").strip()
            model_v = str(r[2] or "").strip()
            yr_s = str(r[3] or "2018").strip()
            cond_v = str(r[4] or "Used").strip() or "Used"
            trans_v = str(r[5] or "Automatic").strip() or "Automatic"
            fuel_v = str(r[6] or "Petrol").strip() or "Petrol"
            km_s = str(r[7] or "0").replace(",", "").strip()
            reg_v = str(r[8] or "Dar es Salaam").strip() or "Dar es Salaam"
            dist_v = str(r[9] or "").strip()
            price_s = str(r[10] if len(r) > 10 else r[9]).replace(",", "").replace("TZS", "").replace("tzs", "").strip()

            if not title_v or not price_s:
                continue
            try:
                p_val = float(price_s)
                if p_val <= 0:
                    continue
                yr_val = int(float(yr_s or "2018"))
                km_val = max(0, int(float(km_s or "0")))
            except ValueError:
                continue

            car = Product(
                author_id=author.id,
                title=title_v,
                ussd_short_name=title_v[:14],
                category="Car",
                price=p_val,
                cover_image=None,
                gallery_images="[]",
                region=reg_v,
                region_code=reg_v[:3].upper(),
                district=dist_v,
                payout_method=author.payout_method or "Lipa Namba - M-Pesa",
                payout_account=author.payout_account or author.phone_number,
                payout_account_name=author.payout_account_name or author.fullname,
                product_code=f"CAR-{uuid.uuid4().hex[:6].upper()}",
                status="Pending Review",
            )
            session.add(car)
            session.commit()
            session.refresh(car)
            session.execute(
                text(
                    "UPDATE product SET car_make = :mk, car_model = :md, car_year = :yr, "
                    "car_condition = :cd, transmission = :tr, fuel_type = :fl, mileage_km = :km WHERE id = :pid"
                ),
                {"mk": make_v, "md": model_v, "yr": yr_val, "cd": cond_v, "tr": trans_v, "fl": fuel_v, "km": km_val, "pid": car.id},
            )
            session.commit()
            created += 1

    return RedirectResponse(
        url=f"/author/showroom?msg={quote(f'Magari {created} yamepakiwa! Sasa piga/pakia picha moja moja kwa kila gari.')}",
        status_code=303,
    )


@app.post("/author/showroom/upload-file")
async def author_upload_showroom_csv(request: Request, sheet_file: UploadFile = File(...)):
    import csv
    import io
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    raw_bytes = await sheet_file.read()
    text_data = raw_bytes.decode("utf-8-sig", errors="ignore").strip()
    lines = [ln for ln in text_data.splitlines() if ln.strip()]
    if lines and lines[0].lower().startswith("sep="):
        lines = lines[1:]
    delim = ";" if ("\n".join(lines[:5])).count(";") > ("\n".join(lines[:5])).count(",") else ","

    created = 0
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        for idx_r, r in enumerate(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)):
            if not r or len(r) < 10:
                continue
            if idx_r == 0 and any(k in "".join(r).lower() for k in ("make", "model", "mwaka", "bei", "price", "kichwa")):
                continue

            title_v = str(r[0] or "").strip()
            make_v = str(r[1] or "").strip()
            model_v = str(r[2] or "").strip()
            yr_s = str(r[3] or "2018").strip()
            cond_v = str(r[4] or "Used").strip() or "Used"
            trans_v = str(r[5] or "Automatic").strip() or "Automatic"
            fuel_v = str(r[6] or "Petrol").strip() or "Petrol"
            km_s = str(r[7] or "0").replace(",", "").strip()
            reg_v = str(r[8] or "Dar es Salaam").strip() or "Dar es Salaam"
            dist_v = str(r[9] or "").strip()
            price_s = str(r[10] if len(r) > 10 else r[9]).replace(",", "").replace("TZS", "").strip()

            if not title_v or not price_s:
                continue
            try:
                p_val = float(price_s)
                if p_val <= 0:
                    continue
                yr_val = int(float(yr_s or "2018"))
                km_val = max(0, int(float(km_s or "0")))
            except ValueError:
                continue

            car = Product(
                author_id=author.id,
                title=title_v,
                ussd_short_name=title_v[:14],
                category="Car",
                price=p_val,
                cover_image=None,
                gallery_images="[]",
                region=reg_v,
                region_code=reg_v[:3].upper(),
                district=dist_v,
                payout_method=author.payout_method or "Lipa Namba - M-Pesa",
                payout_account=author.payout_account or author.phone_number,
                payout_account_name=author.payout_account_name or author.fullname,
                product_code=f"CAR-{uuid.uuid4().hex[:6].upper()}",
                status="Pending Review",
            )
            session.add(car)
            session.commit()
            session.refresh(car)
            session.execute(
                text(
                    "UPDATE product SET car_make = :mk, car_model = :md, car_year = :yr, "
                    "car_condition = :cd, transmission = :tr, fuel_type = :fl, mileage_km = :km WHERE id = :pid"
                ),
                {"mk": make_v, "md": model_v, "yr": yr_val, "cd": cond_v, "tr": trans_v, "fl": fuel_v, "km": km_val, "pid": car.id},
            )
            session.commit()
            created += 1

    return RedirectResponse(
        url=f"/author/showroom?msg={quote(f'Magari {created} yamepakiwa! Sasa piga/pakia picha moja moja kwa kila gari.')}",
        status_code=303,
    )


@app.post("/author/showroom/photo-ajax/{product_id}")
def author_upload_showroom_car_photo_ajax(request: Request, product_id: int, car_photo: UploadFile = File(...)):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=401)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        car = session.get(Product, product_id)
        if not author or not car or car.author_id != author.id or car.category != "Car":
            return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=403)

        up = cloudinary.uploader.upload(car_photo.file, folder="gophigo_showroom", resource_type="image")
        secure_url = up.get("secure_url")
        if secure_url:
            pics = json.loads(car.gallery_images or "[]")
            if secure_url not in pics:
                pics.append(secure_url)
            car.gallery_images = json.dumps(pics)
            if not car.cover_image:
                car.cover_image = secure_url
            session.add(car)
            session.commit()
            return JSONResponse({"ok": True, "image_url": secure_url, "count": len(pics)})

    return JSONResponse({"ok": False, "error": "Upload failed"}, status_code=500)
    
@app.get("/author/hardware", response_class=HTMLResponse)
def author_manage_hardware(request: Request, msg: str = "", err: str = ""):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/hardware", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/hardware", status_code=303)

        stores = session.exec(
            select(Product)
            .where(Product.author_id == author.id, Product.category == "Hardware")
            .order_by(Product.id.desc())
        ).all()

        target_store_id = stores[0].id if stores else 0

        store_opts = "".join(
            f'<option value="{s.id}">{str(s.title).replace("<", "&lt;")} ({s.district or s.region or "-"})</option>'
            for s in stores
        )

        store_rows = ""
        item_photo_cards = ""
        for s in stores:
            hw_items = session.exec(
                select(ShopItem).where(ShopItem.product_id == s.id).order_by(ShopItem.id.desc())
            ).all()
            items_preview = ", ".join(
                f"{it.item_name} [{it.unit} • Stock:{it.stock_qty} @ TZS {it.price:,.0f}]"
                for it in hw_items[:5]
            ) or "Hakuna bidhaa za hardware bado"
            pics = json.loads(s.gallery_images or "[]") or ([s.cover_image] if s.cover_image else [])
            st_color = "#16a34a" if s.status == "Approved" else ("#dc2626" if s.status == "Rejected" else "#d97706")
            store_rows += f"""
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:10px; vertical-align:top;">
                    <strong>{str(s.title).replace("<", "&lt;")}</strong><br>
                    <small style="color:#64748b;">📍 {s.region or '-'} ({s.district or '-'}) • 📸 {len(pics)}</small><br>
                    <small style="color:#334155;">💳 {s.payout_method or '-'}: <strong>{s.payout_account or '-'}</strong></small>
                </td>
                <td style="padding:10px; vertical-align:top; font-size:12.5px; color:#334155;">
                    <strong>Bidhaa ({len(hw_items)}):</strong><br>{items_preview}
                </td>
                <td style="padding:10px; vertical-align:top;">
                    <span style="color:{st_color}; font-weight:800;">{s.status}</span><br>
                    <a href="/hardware/{s.id}" target="_blank" style="display:inline-block; margin-top:4px; font-size:12px; color:#2563eb; text-decoration:none; font-weight:700;">👁️ Fungua Duka</a>
                </td>
            </tr>
            """

            for it in hw_items:
                img_html = (
                    f'<img id="hwimg-{it.id}" src="{it.image_url}" style="width:100%; height:115px; object-fit:contain; border-radius:8px; background:#f8fafc;">'
                    if it.image_url
                    else f'<div id="hwimg-{it.id}" style="width:100%; height:115px; border-radius:8px; background:#fffbeb; border:1px dashed #f59e0b; display:flex; align-items:center; justify-content:center; font-weight:800; color:#92400e; font-size:12.5px;">🧱 Bado Picha</div>'
                )
                item_photo_cards += f"""
                <div style="background:white; border:1px solid #cbd5e1; border-radius:10px; padding:11px; text-align:center; display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <div style="margin-bottom:8px;">{img_html}</div>
                        <strong style="display:block; font-size:13.5px; color:#0f172a;">{str(it.item_name).replace("<", "&lt;")}</strong>
                        <small style="color:#64748b;">{it.unit} • {it.variants or 'Standard'} • TZS {float(it.price):,.0f}</small>
                    </div>
                    <div style="margin-top:8px;">
                        <input type="file" id="hwfile-{it.id}" accept="image/*" capture="environment" style="display:none;" onchange="uploadHwItemPhoto({it.id}, this)">
                        <button type="button" onclick="document.getElementById('hwfile-{it.id}').click()" style="width:100%; background:#0f172a; color:#facc15; border:none; padding:7px 10px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12px;">📷 Picha</button>
                        <div id="hwstatus-{it.id}" style="font-size:11px; font-weight:700; color:#16a34a; margin-top:4px;"></div>
                    </div>
                </div>
                """

        add_item_box = ""
        if stores:
            add_item_box = f"""
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px; border-top:4px solid #0f172a;">
                <h3 style="margin:0 0 6px; color:#0f172a;">➕ Ongeza Kifaa Kimoja Kimoja</h3>
                <p style="margin:0 0 14px; color:#64748b; font-size:13px;">Mfano: Saruji (Mfuko), Nondo 12mm (Pcs/Mita), Mabati 28G (Pcs), Rangi (Lita), Mabomba PVC.</p>

                <form action="/author/hardware/add-item" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:10px;">
                    <select name="product_id" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">{store_opts}</select>
                    <input type="text" name="item_name" placeholder="Jina la Kifaa (mfano: Saruji Twiga)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    <select name="unit" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                        <option value="Mfuko">Mfuko (Bag)</option>
                        <option value="Pcs">Pcs / Ubao / Bati</option>
                        <option value="Mita">Mita (Meter)</option>
                        <option value="Lita">Lita (Litre)</option>
                        <option value="Kg">Kg</option>
                        <option value="Katoni">Katoni / Box</option>
                    </select>
                    <input type="text" name="variants" placeholder="Saizi / Rangi (mfano: 42.5N / Nyeupe)" value="Standard" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    <input type="number" name="weight_kg" placeholder="Uzito Kg (mfano: 50)" value="1.0" min="0.1" step="0.1" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    <input type="number" name="price" placeholder="Bei TZS (mfano: 18500)" min="100" step="50" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    <input type="number" name="stock_qty" placeholder="Stock (mfano: 100)" value="50" min="1" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    <div>
                        <label style="font-size:11px; color:#64748b; display:block;">Picha ya Kifaa (Hiari):</label>
                        <input type="file" name="item_photo" accept="image/*" style="width:100%; font-size:12px;">
                    </div>
                    <button type="submit" style="grid-column:1 / -1; background:#0f172a; color:#facc15; border:none; padding:12px; border-radius:8px; font-weight:800; font-size:14.5px; cursor:pointer;">
                        + Hifadhi Kifaa Kwenye Hardware
                    </button>
                </form>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px; border-top:4px solid #2563eb;">
                <h3 style="margin:0 0 6px; color:#1e3a8a;">📷 Pakia Picha Moja Moja kwa Kila Kifaa</h3>
                <p style="margin:0 0 14px; color:#64748b; font-size:13px;">Bonyeza <strong>📷 Picha</strong> kupiga au kuchagua picha ya kifaa husika moja kwa moja.</p>
                <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(195px, 1fr)); gap:12px;">
                    {item_photo_cards or '<p style="grid-column:1/-1; color:#64748b; text-align:center;">Hakuna vifaa vilivyohifadhiwa bado.</p>'}
                </div>
            </div>
            """

        saved_phone = str(author.payout_account or author.phone_number or "").replace('"', "&quot;")
        saved_name = str(author.payout_account_name or author.fullname or "").replace('"', "&quot;")

    region_options = "".join(
        f'<option value="{reg}" {"selected" if reg == "Dar es Salaam" else ""}>{reg}</option>'
        for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
    )
    default_districts = "".join(
        f'<option value="{d}">{d}</option>'
        for d in TZ_REGIONS_DISTRICTS.get("Dar es Salaam", [])
    )
    regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Maduka ya Hardware — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {get_navbar(request)}
    <div style="max-width:980px; margin:28px auto; padding:0 15px;">
        {banner}

        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:24px;">
            <h2 style="margin:0 0 6px; color:#0f172a;">🧱 Sajili Duka la Hardware (Vifaa vya Ujenzi &amp; Mafundi)</h2>
            <p style="margin:0 0 16px; color:#64748b; font-size:13px;">Weka taarifa za duka la hardware, Lipa Namba/akaunti yako, na picha angalau 3 za duka/vifaa.</p>

            <!-- Standardised Excel / CSV Form kwa Hardware (NJE YA add form) -->
            <div style="background:#fffbeb; border:1.5px dashed #d97706; padding:14px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:18px;">
                <div>
                    <strong style="font-size:13px; color:#92400e;">📋 Pakia Vifaa Vingi kwa Standard Excel / CSV (Bila Picha Kwanza):</strong>
                    <div style="font-size:12px; color:#78350f;">Pakua fomu, jaza vifaa vyako, pakia hapa, kisha tumia kitufe cha <strong>📷 Picha</strong> kupakia picha moja moja kwa kila kifaa.</div>
                    <div style="margin-top:6px; display:flex; gap:8px; flex-wrap:wrap;">
                        <a href="/author/hardware/template.xlsx" style="background:#0f172a; color:#facc15; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua Excel (.xls)</a>
                        <a href="/author/hardware/template.csv" style="background:#334155; color:white; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua CSV</a>
                    </div>
                </div>
                <form action="/author/hardware/upload-file/{target_store_id}" method="POST" enctype="multipart/form-data" style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:0;">
                    <input type="file" name="sheet_file" accept=".xls,.csv,.txt" required style="background:white; padding:6px; border:1px solid #cbd5e1; border-radius:6px; font-size:12.5px;">
                    <button type="submit" style="background:#d97706; color:white; border:none; padding:9px 15px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12.5px;">⬆️ Pakia Fomu ya Vifaa</button>
                </form>
            </div>

            <form action="/author/hardware/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px;">
                <input type="text" name="title" placeholder="Jina la Hardware (mfano: Gophigo Hardware Kigamboni)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <select name="region" id="hwRegSel" onchange="updateHwDists()" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    {region_options}
                </select>
                <select name="district" id="hwDistSel" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    {default_districts}
                </select>
                <input type="text" name="street_landmark" placeholder="Mtaa / Eneo (mfano: Mjimwema)" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <input type="tel" name="contact_phone" value="{saved_phone}" placeholder="Simu ya Hardware (07...)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">

                <div style="grid-column:1 / -1; background:#f8fafc; padding:12px; border-radius:8px; border:1px solid #e2e8f0;">
                    <strong style="font-size:13px; color:#0f172a; display:block; margin-bottom:8px;">💳 Taarifa za Kupokea Malipo:</strong>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px;">
                        <select name="payout_method" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                            <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                            <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas</option>
                            <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                            <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                            <option value="Simu - M-Pesa">Simu - M-Pesa</option>
                            <option value="Benki - CRDB">Benki - CRDB</option>
                            <option value="Benki - NMB">Benki - NMB</option>
                        </select>
                        <input type="text" name="payout_account" value="{saved_phone}" placeholder="Lipa Namba / Simu / Akaunti" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                        <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Mpokeaji" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    </div>
                </div>

                <div style="grid-column:1 / -1; background:#fffbeb; padding:14px; border-radius:8px; border:1.5px dashed #d97706;">
                    <label style="display:block; font-size:13px; font-weight:700; color:#92400e; margin-bottom:6px;">
                        📸 Picha za Hardware (Chagua Picha Angalau 3):
                    </label>
                    <input type="file" name="photos" accept="image/*" multiple required style="width:100%; padding:8px; background:white; border:1px solid #cbd5e1; border-radius:7px; box-sizing:border-box;">
                </div>

                <div style="grid-column:1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px;">
                    <input type="checkbox" id="acceptHwTerms" name="accept_driver_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                    <label for="acceptHwTerms" style="font-size:12.5px; color:#78350f; line-height:1.5; cursor:pointer;">
                        <strong>Sera ya Zero Custody &amp; Nauli ya Dereva:</strong> Ninakubali masharti ya <strong>GOPHIGO</strong> na nitawajibika kwa uhalisia wa vifaa, bei, na uthibitisho wa Delivery PIN.
                    </label>
                </div>

                <button type="submit" style="grid-column:1 / -1; background:#16a34a; color:white; border:none; padding:13px; border-radius:8px; font-weight:800; font-size:15px; cursor:pointer;">
                    💾 Hifadhi Duka la Hardware
                </button>
            </form>
        </div>

        {add_item_box}

        <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); overflow-x:auto;">
            <h3 style="margin:0 0 12px; color:#0f172a;">🏗️ Maduka Yako ya Hardware</h3>
            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                <thead>
                    <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                        <th style="padding:10px;">Hardware &amp; Malipo</th>
                        <th style="padding:10px;">Bidhaa Zilizopo</th>
                        <th style="padding:10px;">Hali</th>
                    </tr>
                </thead>
                <tbody>{store_rows or '<tr><td colspan="3" style="padding:18px; text-align:center; color:#64748b;">Bado hujasajili duka la hardware.</td></tr>'}</tbody>
            </table>
        </div>
    </div>

    <script>
    const HW_TZ_DATA = {regions_json};
    function updateHwDists() {{
        const reg = document.getElementById('hwRegSel').value;
        const distSel = document.getElementById('hwDistSel');
        distSel.innerHTML = '';
        (HW_TZ_DATA[reg] || []).forEach(d => {{
            const opt = document.createElement('option');
            opt.value = d;
            opt.textContent = d;
            distSel.appendChild(opt);
        }});
    }}

    async function uploadHwItemPhoto(itemId, input) {{
        if (!input.files || !input.files.length) return;
        const st = document.getElementById('hwstatus-' + itemId);
        if (st) st.textContent = '⏳ Inapakia...';
        const fd = new FormData();
        fd.append('item_photo', input.files[0]);
        try {{
            const res = await fetch('/author/hardware/item-photo-ajax/' + itemId, {{
                method: 'POST',
                body: fd
            }});
            const data = await res.json();
            if (data.ok && data.image_url) {{
                const imgBox = document.getElementById('hwimg-' + itemId);
                if (imgBox) {{
                    if (imgBox.tagName === 'IMG') {{
                        imgBox.src = data.image_url;
                    }} else {{
                        imgBox.outerHTML = '<img id="hwimg-' + itemId + '" src="' + data.image_url + '" style="width:100%; height:115px; object-fit:contain; border-radius:8px; background:#f8fafc;">';
                    }}
                }}
                if (st) st.textContent = '✅ Imepanda';
            }} else {{
                if (st) st.textContent = '❌ Imeshindwa';
            }}
        }} catch (e) {{
            if (st) st.textContent = '❌ Tatizo la mtandao';
        }}
    }}
    </script>
    {FOOTER}
</body>
</html>"""

@app.post("/author/hardware/add")
async def author_add_hardware(
    request: Request,
    title: str = Form(...),
    region: str = Form(...),
    district: str = Form(""),
    street_landmark: str = Form(""),
    contact_phone: str = Form(...),
    payout_method: str = Form(...),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    accept_driver_terms: str = Form(""),
    photos: list[UploadFile] = File(...),
):
    from urllib.parse import quote
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/hardware", status_code=303)

    if accept_driver_terms != "yes":
        return HTMLResponse(
            "<script>alert('❌ Tafadhali kubali masharti ya Sera ya Zero Custody na Nauli ya Dereva kwanza.'); window.history.back();</script>",
            status_code=400,
        )

    valid_photos = [p for p in photos if p and p.filename]
    if len(valid_photos) < 3:
        return RedirectResponse(
            url=f"/author/hardware?err={quote('Tafadhali pakia picha zisizopungua 3 za duka la hardware.')}",
            status_code=303,
        )   
    uploaded_urls: list[str] = []
    for photo in valid_photos[:8]:
        up = cloudinary.uploader.upload(photo.file, folder="gophigo_hardware", resource_type="image")
        if up.get("secure_url"):
            uploaded_urls.append(up["secure_url"])

    if len(uploaded_urls) < 3:
        return RedirectResponse(
            url=f"/author/hardware?err={quote('Imeshindwa kupakia angalau picha 3. Jaribu tena.')}",
            status_code=303,
        )

    full_district = f"{district.strip()} ({street_landmark.strip()})".strip(" ()") if street_landmark.strip() else district.strip()

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/hardware", status_code=303)

        hw = Product(
            author_id=author.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category="Hardware",
            price=1000.0,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region.strip(),
            region_code=region.strip()[:3].upper(),
            district=full_district,
            payout_method=payout_method.strip(),
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip().title(),
            product_code=f"HW-{uuid.uuid4().hex[:6].upper()}",
            status="Pending Review",
        )
        session.add(hw)
        session.commit()
        session.refresh(hw)

        session.execute(
            text("UPDATE product SET contact_phone = :cp WHERE id = :pid"),
            {"cp": contact_phone.strip() or payout_account.strip(), "pid": hw.id},
        )
        session.commit()

    return RedirectResponse(
        url=f"/author/hardware?msg={quote('Duka la hardware limesajiliwa! Sasa unaweza kuongeza vifaa vya ujenzi hapa chini.')}",
        status_code=303,
    )


@app.post("/author/hardware/add-item")
async def author_add_hardware_item(
    request: Request,
    product_id: int = Form(...),
    item_name: str = Form(...),
    unit: str = Form("Mfuko"),
    variants: str = Form("Standard"),
    weight_kg: float = Form(1.0),
    price: float = Form(...),
    stock_qty: int = Form(50),
    item_photo: Optional[UploadFile] = File(None),
):
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/hardware", status_code=303)

    img_url = None
    if item_photo and item_photo.filename:
        try:
            up = cloudinary.uploader.upload(item_photo.file, folder="gophigo_hardware_items", resource_type="image")
            img_url = up.get("secure_url")
        except Exception as e:
            print("Hardware item photo upload note:", e)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        hw = session.get(Product, product_id)
        if not author or not hw or hw.author_id != author.id or hw.category != "Hardware":
            return RedirectResponse(url="/author/hardware", status_code=303)

        p_val = float(price or 0)
        if p_val <= 0 or not (item_name or "").strip():
            return RedirectResponse(
                url=f"/author/hardware?err={quote('Weka jina la kifaa na bei sahihi.')}",
                status_code=303,
            )

        session.add(
            ShopItem(
                product_id=hw.id,
                sku=f"HW-{uuid.uuid4().hex[:5].upper()}",
                item_name=item_name.strip(),
                category_tag="Hardware",
                unit=(unit or "Mfuko").strip(),
                price=p_val,
                weight_kg=max(0.1, float(weight_kg or 1.0)),
                variants=(variants or "Standard").strip(),
                stock_qty=max(1, int(stock_qty or 1)),
                image_url=img_url,
            )
        )
        if float(hw.price or 0) <= 1000.0 or p_val < float(hw.price or 0):
            hw.price = p_val
            session.add(hw)
        session.commit()

    return RedirectResponse(
        url=f"/author/hardware?msg={quote(f'Kifaa \"{item_name.strip()}\" kimeongezwa kwenye hardware!')}",
        status_code=303,
    )


@app.get("/hardware/{product_id}", response_class=HTMLResponse)
def view_hardware_storefront(request: Request, product_id: int, q: str = ""):
    with Session(engine) as session:
        hw = session.get(Product, product_id)
        if not hw or hw.category != "Hardware":
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Duka la hardware halikupatikana.</h2>{FOOTER}",
                status_code=404,
            )

        meta = session.execute(text("SELECT contact_phone FROM product WHERE id = :pid"), {"pid": hw.id}).first()
        s_phone = (meta[0] if (meta and meta[0]) else hw.payout_account) or ""
        pics = json.loads(hw.gallery_images or "[]") or ([hw.cover_image] if hw.cover_image else [])
        gallery_html = "".join(
            f'<img src="{u}" style="width:100%; height:175px; object-fit:cover; border-radius:10px;">'
            for u in pics[:4]
        )

        query = select(ShopItem).where(ShopItem.product_id == hw.id, ShopItem.is_available == True)
        if q:
            query = query.where(ShopItem.item_name.contains(q))
        items = session.exec(query).all()

        item_cards = ""
        for it in items:
            max_stk = max(0, int(it.stock_qty or 0))
            img_box = (
                f'<img src="{it.image_url}" style="width:100%; height:125px; object-fit:contain; border-radius:8px; margin-bottom:8px; background:#f8fafc;">'
                if it.image_url
                else '<div style="width:100%; height:95px; border-radius:8px; margin-bottom:8px; background:#fffbeb; border:1px dashed #f59e0b; display:flex; align-items:center; justify-content:center; font-weight:800; color:#92400e; font-size:13px;">🧱 HARDWARE</div>'
            )
            item_cards += f"""
            <div style="background:white; border:1px solid #e2e8f0; border-radius:12px; padding:12px; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    {img_box}
                    <span style="background:#fef3c7; color:#92400e; padding:2px 7px; border-radius:4px; font-size:10.5px; font-weight:800;">{it.unit} • {it.weight_kg} kg • Stock: {max_stk}</span>
                    <h4 style="margin:6px 0 3px; font-size:14.5px; color:#0f172a;">{str(it.item_name).replace("<", "&lt;")}</h4>
                    <div style="font-size:11.5px; color:#64748b;">{it.variants or 'Standard'}</div>
                    <div style="color:#16a34a; font-weight:900; font-size:15px; margin-top:4px;">TZS {float(it.price):,.0f} / {it.unit}</div>
                </div>
                <div style="display:flex; align-items:center; justify-content:space-between; margin-top:10px; padding-top:8px; border-top:1px solid #f1f5f9;">
                    <button type="button" onclick="stepHwQty({it.id}, -1)" style="width:30px; height:30px; border-radius:6px; border:1px solid #cbd5e1; background:#f8fafc; font-weight:900; cursor:pointer;">−</button>
                    <input type="number" id="hwqty_{it.id}" name="qty_{it.id}" class="hw-qty-inp" data-price="{float(it.price)}" data-weight="{float(it.weight_kg)}" data-name="{str(it.item_name).replace('"', '&quot;')}" data-unit="{it.unit}" value="0" min="0" max="{max_stk}" {"disabled" if max_stk <= 0 else ""} onchange="recalcHwCart()" style="width:48px; text-align:center; border:1px solid #cbd5e1; border-radius:6px; padding:4px; font-weight:800;">
                    <button type="button" onclick="stepHwQty({it.id}, 1)" style="width:30px; height:30px; border-radius:6px; border:none; background:#16a34a; color:white; font-weight:900; cursor:pointer;">+</button>
                </div>
            </div>
            """

        wa_digits = _normalize_tz_phone(s_phone)

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{hw.title} — Gophigo Hardware</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {get_navbar(request)}
    <div style="max-width:980px; margin:25px auto; padding:0 15px;">
        <div style="background:white; padding:20px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <div>
                    <span style="background:#d97706; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:800;">🧱 HARDWARE &amp; BUILDING MATERIALS</span>
                    <h1 style="margin:8px 0 4px; font-size:24px;">{str(hw.title).replace("<", "&lt;")}</h1>
                    <p style="margin:0; color:#64748b; font-size:13.5px;">📍 {hw.district or ''}, {hw.region or ''}</p>
                </div>
                <div style="display:flex; gap:8px;">
                    <a href="tel:{s_phone}" style="background:#0f172a; color:white; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:700;">📞 Piga Hardware</a>
                    <a href="https://wa.me/{wa_digits}" target="_blank" style="background:#25D366; color:white; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:700;">💬 WhatsApp</a>
                </div>
            </div>
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-top:12px;">{gallery_html}</div>
        </div>

        <form method="GET" action="/hardware/{hw.id}" style="display:flex; gap:8px; margin-bottom:16px; flex-wrap:wrap;">
            <input type="text" name="q" value="{q}" placeholder="Tafuta saruji, nondo, mabati, rangi..." style="flex:1; min-width:200px; padding:10px; border:1px solid #cbd5e1; border-radius:8px;">
            <button type="submit" style="background:#0f172a; color:white; border:none; padding:10px 18px; border-radius:8px; font-weight:700; cursor:pointer;">🔍 Tafuta</button>
        </form>

        <form action="/hardware/{hw.id}/checkout" method="POST">
            <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(205px, 1fr)); gap:12px; margin-bottom:22px;">
                {item_cards or '<p style="background:white; padding:20px; border-radius:10px; grid-column:1/-1;">Hakuna vifaa vilivyopatikana.</p>'}
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">🚚 1. Usafirishaji wa Vifaa (Delivery / Pickup)</h3>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px; margin-bottom:14px;">
                    <select id="hwVehSel" name="vehicle_type" onchange="recalcHwCart()" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                        <option value="Bodaboda">🏍️ Bodaboda (Vifaa vidogo)</option>
                        <option value="Bajaji">🛺 Bajaji (Mizigo ya wastani)</option>
                        <option value="Kirikuu / Van">🚐 Kirikuu / Canter (Saruji, Nondo, Mabati)</option>
                        <option value="Pickup">🏪 Kuchukua Mwenyewe (Pickup — Bure)</option>
                    </select>
                    <input type="text" name="delivery_address" placeholder="Site / Mtaa / Eneo la Kupokelea" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                </div>

                <div style="background:#f0fdf4; border:2px solid #16a34a; padding:16px; border-radius:12px; margin-bottom:16px;">
                    <div style="font-size:12px; font-weight:800; color:#166534;">🛒 KIKAPU CHA VIFAA (<span id="hwKgTxt">0.0 kg</span>)</div>
                    <div id="hwCartLines" style="font-size:13px; color:#334155; margin:6px 0;">Bado hujachagua kifaa chochote.</div>
                    <div style="display:flex; justify-content:space-between; font-size:13.5px; border-top:1px dashed #86efac; padding-top:8px;">
                        <span>Vifaa: <strong id="hwSubTxt">TZS 0</strong></span>
                        <span>Usafiri: <strong id="hwShipTxt">TZS 2,500</strong></span>
                    </div>
                    <div style="font-size:20px; font-weight:900; color:#15803d; text-align:right; margin-top:6px;">JUMLA KUU: <span id="hwGrandTxt">TZS 2,500</span></div>
                </div>

                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-bottom:14px;">
                    <input type="text" name="customer_name" placeholder="Jina Lako Kamili" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
                    <input type="tel" name="phone_number" placeholder="Namba ya Simu ya Malipo (07...)" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
                </div>

                <button type="submit" id="hwPayBtn" style="width:100%; background:#16a34a; color:white; border:none; padding:14px; border-radius:10px; font-weight:900; font-size:15.5px; cursor:pointer;">
                    📲 Lipia &amp; Weka Oda ya Hardware
                </button>
            </div>
        </form>
    </div>

    <script>
    function stepHwQty(id, delta) {{
        const inp = document.getElementById('hwqty_' + id);
        if (!inp || inp.disabled) return;
        const cur = parseInt(inp.value || '0', 10);
        const mx = parseInt(inp.getAttribute('max') || '999', 10);
        inp.value = Math.max(0, Math.min(mx, cur + delta));
        recalcHwCart();
    }}

    function recalcHwCart() {{
        let sub = 0, kg = 0, lines = [];
        document.querySelectorAll('.hw-qty-inp').forEach(inp => {{
            const q = parseInt(inp.value || '0', 10);
            if (q > 0) {{
                const pr = parseFloat(inp.getAttribute('data-price') || '0');
                const wt = parseFloat(inp.getAttribute('data-weight') || '1.0');
                const nm = inp.getAttribute('data-name') || '';
                const un = inp.getAttribute('data-unit') || '';
                sub += q * pr;
                kg += q * wt;
                lines.push('• <strong>' + nm + '</strong> x' + q + ' ' + un + ' = TZS ' + (q * pr).toLocaleString());
            }}
        }});

        const v = document.getElementById('hwVehSel').value;
        let ship = 0;
        if (v === 'Bodaboda') ship = 2500;
        else if (v === 'Bajaji') ship = 5000;
        else if (v === 'Kirikuu / Van') ship = 15000;
        else ship = 0;

        const grand = sub + ship;
        document.getElementById('hwKgTxt').textContent = kg.toFixed(1) + ' kg';
        document.getElementById('hwCartLines').innerHTML = lines.length ? lines.join('<br>') : 'Bado hujachagua kifaa chochote.';
        document.getElementById('hwSubTxt').textContent = 'TZS ' + sub.toLocaleString();
        document.getElementById('hwShipTxt').textContent = 'TZS ' + ship.toLocaleString();
        document.getElementById('hwGrandTxt').textContent = 'TZS ' + grand.toLocaleString();
        document.getElementById('hwPayBtn').textContent = '📲 Lipia & Weka Oda ya Hardware (TZS ' + grand.toLocaleString() + ')';
    }}
    </script>
    {FOOTER}
</body>
</html>"""


@app.post("/hardware/{product_id}/checkout")
async def submit_hardware_checkout(
    request: Request,
    product_id: int,
    vehicle_type: str = Form("Bodaboda"),
    delivery_address: str = Form(...),
    customer_name: str = Form(...),
    phone_number: str = Form(...),
):
    import httpx

    form = await request.form()
    with Session(engine) as session:
        hw = session.get(Product, product_id)
        if not hw or hw.category != "Hardware":
            return RedirectResponse("/", status_code=303)

        items = session.exec(select(ShopItem).where(ShopItem.product_id == hw.id)).all()
        goods_total = 0.0
        total_kg = 0.0
        lines = []
        picked_pairs = []

        for it in items:
            raw_q = form.get(f"qty_{it.id}")
            q = int(raw_q) if (raw_q and str(raw_q).isdigit()) else 0
            if q > 0:
                if int(it.stock_qty or 0) < q:
                    return HTMLResponse(
                        f"<script>alert('Stock ya {it.item_name} haitoshi (imebaki {it.stock_qty}).'); window.history.back();</script>",
                        status_code=400,
                    )
                sub = q * float(it.price)
                goods_total += sub
                total_kg += q * float(it.weight_kg or 1.0)
                lines.append(f"{it.item_name} x{q} {it.unit} (TZS {sub:,.0f})")
                picked_pairs.append((it, q))

        if goods_total <= 0:
            return HTMLResponse(
                "<script>alert('Chagua angalau kifaa kimoja cha hardware!'); window.history.back();</script>",
                status_code=400,
            )

        for it_obj, q_bought in picked_pairs:
            it_obj.stock_qty = max(0, int(it_obj.stock_qty or 0) - q_bought)
            session.add(it_obj)

        ship_fee = 0.0 if vehicle_type == "Pickup" else (15000.0 if "Kirikuu" in vehicle_type else (5000.0 if vehicle_type == "Bajaji" else 2500.0))
        fee = round(goods_total * 0.10, 2)
        share = round(goods_total - fee, 2)
        grand_total = round(goods_total + ship_fee, 2)
        ref = f"HW-{uuid.uuid4().hex[:6].upper()}"
        otp = str(random.randint(1000, 9999))

        cust_email = get_signed_cookie(request, "customer_email")
        cust = session.exec(select(Customer).where(Customer.email == cust_email)).first() if cust_email else None
        if not cust:
            cust = session.exec(select(Customer)).first()
        if not cust:
            cust = Customer(
                fullname=customer_name.strip(),
                email=f"guest_{uuid.uuid4().hex[:6]}@gophigo.co.tz",
                password="guest_checkout_only",
            )
            session.add(cust)
            session.commit()
            session.refresh(cust)

        p = Purchase(
            customer_id=cust.id,
            author_id=hw.author_id,
            book_title=f"{hw.title} ({vehicle_type})",
            format_bought="Hardware",
            phone_number=phone_number.strip(),
            region=hw.region,
            reference=ref,
            status="pending",
            amount_paid=grand_total,
            gophigo_fee=fee,
            partner_share=share,
        )
        session.add(p)
        session.commit()
        session.refresh(p)

        session.execute(
            text(
                "UPDATE purchase SET product_id = :pid, fulfillment_type = :ft, vehicle_type = :vt, "
                "delivery_address = :da, order_details = :od, delivery_otp = :otp, delivery_fare = :df WHERE id = :id"
            ),
            {
                "pid": hw.id,
                "ft": "Pickup" if vehicle_type == "Pickup" else "Delivery",
                "vt": vehicle_type,
                "da": delivery_address.strip(),
                "od": ", ".join(lines),
                "otp": otp,
                "df": ship_fee,
                "id": p.id,
            },
        )
        session.commit()

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        norm_phone = _normalize_tz_phone(phone_number)
        if snippe_key and norm_phone and len(norm_phone) == 12:
            name_parts = customer_name.strip().split()
            try:
                httpx.post(
                    "https://api.snippe.sh/v1/payments",
                    json={
                        "payment_type": "mobile",
                        "details": {"amount": int(round(grand_total)), "currency": "TZS"},
                        "phone_number": norm_phone,
                        "customer": {
                            "firstname": name_parts[0] if name_parts else "Mteja",
                            "lastname": name_parts[-1] if len(name_parts) > 1 else "Gophigo",
                            "email": "hardware@gophigo.co.tz",
                        },
                        "webhook_url": "https://www.gophigo.co.tz/payments/webhook",
                        "metadata": {"purchase_reference": ref},
                    },
                    headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                    timeout=15.0,
                )
            except Exception as e:
                print("Snippe Hardware push error:", e)

    return RedirectResponse(url=f"/track/{ref}", status_code=303)


@app.get("/admin/hardware", response_class=HTMLResponse)
def admin_manage_hardware(request: Request, msg: str = "", err: str = ""):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        stores = session.exec(
            select(Product).where(Product.category == "Hardware").order_by(Product.id.desc())
        ).all()

        rows = ""
        for s in stores:
            hw_items = session.exec(select(ShopItem).where(ShopItem.product_id == s.id)).all()
            pics = json.loads(s.gallery_images or "[]") or ([s.cover_image] if s.cover_image else [])
            thumbs = "".join(
                f'<a href="{u}" target="_blank"><img src="{u}" style="width:48px; height:42px; object-fit:cover; border-radius:5px; border:1px solid #cbd5e1;"></a>'
                for u in pics[:4]
            )
            st_val = getattr(s, "status", None) or "Pending Review"
            st_color = "#16a34a" if st_val == "Approved" else ("#dc2626" if st_val == "Rejected" else "#d97706")
            rows += f"""
            <tr style="border-bottom:1px solid #eee;">
                <td style="padding:10px;">
                    <strong>{str(s.title).replace("<", "&lt;")}</strong> ({len(hw_items)} bidhaa)<br>
                    <small style="color:#64748b;">💳 {s.payout_method or '-'}: {s.payout_account or '-'}</small>
                    <div style="display:flex; gap:5px; margin-top:5px; flex-wrap:wrap;">{thumbs}</div>
                </td>
                <td style="padding:10px;">{s.region or '-'} ({s.district or '-'})</td>
                <td style="padding:10px;">
                    <div style="color:{st_color}; font-weight:800; margin-bottom:6px;">{st_val}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <form method="post" action="/admin/hardware/approve/{s.id}" style="margin:0;">
                            <button type="submit" style="background:#16a34a; color:#fff; border:none; padding:6px 11px; border-radius:5px; cursor:pointer; font-size:12px; font-weight:700;">✓ Approve</button>
                        </form>
                        <form method="post" action="/admin/hardware/reject/{s.id}" style="margin:0;">
                            <button type="submit" style="background:#dc2626; color:#fff; border:none; padding:6px 11px; border-radius:5px; cursor:pointer; font-size:12px; font-weight:700;">✕ Reject</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
    elif err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:10px 14px; border-radius:8px; margin-bottom:14px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return HTMLResponse(f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Admin — Maduka ya Hardware</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
    {get_navbar(request)}
    <div style="max-width:1020px; margin:28px auto; padding:0 15px;">
        <div style="background:#fff; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,.06); overflow-x:auto;">
            <h2 style="margin:0 0 14px;">🧱 Simamia &amp; Approve Maduka ya Hardware</h2>
            {banner}
            <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                <thead>
                    <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                        <th style="padding:10px;">Hardware &amp; Picha</th>
                        <th style="padding:10px;">Mahali</th>
                        <th style="padding:10px;">Hali &amp; Hatua</th>
                    </tr>
                </thead>
                <tbody>{rows or '<tr><td colspan="3" style="padding:18px; text-align:center; color:#64748b;">Hakuna duka la hardware lililowasilishwa bado.</td></tr>'}</tbody>
            </table>
        </div>
    </div>
    {FOOTER}
</body>
</html>""")


@app.post("/admin/hardware/approve/{product_id}")
def admin_approve_hardware(request: Request, product_id: int):
    from urllib.parse import quote
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        s = session.get(Product, product_id)
        if s and s.category == "Hardware":
            s.status = "Approved"
            session.add(s)
            session.commit()
            return RedirectResponse(url=f"/admin/hardware?msg={quote(f'Hardware \"{s.title}\" imeidhinishwa!')}", status_code=303)
    return RedirectResponse(url="/admin/hardware", status_code=303)


@app.post("/admin/hardware/reject/{product_id}")
def admin_reject_hardware(request: Request, product_id: int):
    from urllib.parse import quote
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        s = session.get(Product, product_id)
        if s and s.category == "Hardware":
            s.status = "Rejected"
            session.add(s)
            session.commit()
            return RedirectResponse(url=f"/admin/hardware?err={quote(f'Hardware \"{s.title}\" imekataliwa.')}", status_code=303)
    return RedirectResponse(url="/admin/hardware", status_code=303)

@app.post("/author/restaurants/dispatch/{purchase_id}")
def dispatch_restaurant_rider(
    request: Request,
    purchase_id: int,
    vehicle_type: str = Form("Bodaboda"),
    rider_name: str = Form(...),
    rider_phone: str = Form(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        p = session.get(Purchase, purchase_id)
        if p:
            session.execute(
                text(
                    "UPDATE purchase SET vehicle_type = :vt, rider_name = :rn, rider_phone = :rp, delivery_status = 'in_transit' WHERE id = :pid"
                ),
                {"vt": vehicle_type, "rn": rider_name.strip(), "rp": rider_phone.strip(), "pid": p.id},
            )
            session.commit()

    return RedirectResponse(url="/author/restaurants", status_code=303)


# --- CUSTOMER: ORDER FOOD (DELIVERY / TAKE-AWAY / TABLE BOOKING) & LIVE TRACKING ---

@app.get("/restaurant/{product_id}", response_class=HTMLResponse)
def view_restaurant_page(request: Request, product_id: int):
    with Session(engine) as session:
        rest = session.get(Product, product_id)
        if not rest or rest.category != "Restaurant":
            return HTMLResponse(f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Mgahawa haupatikani.</h2>{FOOTER}", status_code=404)

        coords_row = session.execute(
            text("SELECT latitude, longitude, contact_phone FROM product WHERE id = :pid"),
            {"pid": rest.id},
        ).first()
        r_lat = coords_row[0] if (coords_row and coords_row[0] is not None) else -6.8235
        r_lng = coords_row[1] if (coords_row and coords_row[1] is not None) else 39.2695
        r_phone = (coords_row[2] if (coords_row and coords_row[2]) else rest.payout_account) or ""

        pics = json.loads(rest.gallery_images or "[]")
        if not pics and rest.cover_image:
            pics = [rest.cover_image]
        gallery_html = "".join([f'<img src="{u}" style="width:100%; height:190px; object-fit:cover; border-radius:10px;">' for u in pics])

        menu_items = session.exec(
            select(RestaurantMenuItem).where(RestaurantMenuItem.product_id == rest.id, RestaurantMenuItem.is_available == True)
        ).all()

        grouped_menu = {}
        for m in menu_items:
            tag = m.category_tag or "Main Dish"
            grouped_menu.setdefault(tag, []).append(m)

        menu_rows = ""
        for tag, items_in_tag in grouped_menu.items():
            menu_rows += f'<div style="background:#f8fafc; padding:8px 12px; font-weight:800; font-size:13px; color:#d35400; border-bottom:1px solid #e2e8f0; text-transform:uppercase;">🍽️ {tag}</div>'
            for m in items_in_tag:
                menu_rows += f"""
                <div style="display:flex; justify-content:space-between; align-items:center; padding:12px; border-bottom:1px solid #eee; gap:10px;">
                    <div>
                        <strong style="font-size:15px; color:#2c3e50;">{m.item_name}</strong>
                        <div style="color:#27ae60; font-weight:bold; font-size:14px;">TZS {m.price:,.0f}</div>
                    </div>
                    <div style="display:flex; align-items:center; gap:6px;">
                        <button type="button" onclick="stepMenuQty({m.id}, -1)" style="width:32px; height:32px; border-radius:8px; border:1px solid #cbd5e1; background:#f1f5f9; font-weight:900; font-size:16px; cursor:pointer;">−</button>
                        <input type="number" id="qty_input_{m.id}" name="qty_{m.id}" class="menu-qty-input" data-price="{float(m.price)}" data-name="{m.item_name}" value="0" min="0" max="50" onchange="recalcOrderCart()" style="width:46px; padding:6px 2px; border:1px solid #cbd5e1; border-radius:8px; text-align:center; font-weight:900; font-size:14px;">
                        <button type="button" onclick="stepMenuQty({m.id}, 1)" style="width:32px; height:32px; border-radius:8px; border:none; background:#27ae60; color:white; font-weight:900; font-size:16px; cursor:pointer;">+</button>
                    </div>
                </div>
                """

        wa_digits = _normalize_tz_phone(r_phone)

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{rest.title} — Menyu, Delivery &amp; Table Booking</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:920px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <div>
                        <span style="background:#d35400; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">🍽️ RESTAURANT MENU</span>
                        <h1 style="margin:8px 0 4px; font-size:24px;">{rest.title}</h1>
                        <p style="margin:0; color:#7f8c8d; font-size:14px;">📍 {rest.district or ''}, {rest.region or ''}</p>
                    </div>
                    <div style="display:flex; gap:8px;">
                        <a href="tel:{r_phone}" style="background:#2c3e50; color:white; padding:9px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:bold;">📞 Piga Mgahawa</a>
                        <a href="https://wa.me/{wa_digits}?text=Habari%20{rest.title}%2C%20nataka%20kuweka%20oda%20kupitia%20Gophigo" target="_blank" style="background:#25D366; color:white; padding:9px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:bold;">💬 WhatsApp</a>
                    </div>
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px; margin-top:14px;">
                    {gallery_html}
                </div>
            </div>

            <form action="/restaurant/{rest.id}/order" method="POST" style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">1. Chagua Aina ya Huduma</h3>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:10px; margin-bottom:18px;">
                    <label style="border:1.5px solid #e67e22; padding:12px; border-radius:8px; cursor:pointer; background:#fffaf5;">
                        <input type="radio" name="fulfillment_type" value="Delivery" checked onclick="toggleOrderMode('Delivery')">
                        <strong>🛵 Food Delivery</strong><br><small style="color:#7f8c8d;">Nauli inapimwa kwa umbali (GPS)</small>
                    </label>
                    <label style="border:1.5px solid #ccc; padding:12px; border-radius:8px; cursor:pointer;">
                        <input type="radio" name="fulfillment_type" value="Take-away" onclick="toggleOrderMode('Take-away')">
                        <strong>🥡 Take-away</strong><br><small style="color:#7f8c8d;">Bure (Unapitia mwenyewe)</small>
                    </label>
                    <label style="border:1.5px solid #ccc; padding:12px; border-radius:8px; cursor:pointer;">
                        <input type="radio" name="fulfillment_type" value="Table Booking" onclick="toggleOrderMode('Table Booking')">
                        <strong>🍽️ Weka Meza (Dine-In)</strong><br><small style="color:#7f8c8d;">Hifadhi meza &amp; chakula</small>
                    </label>
                </div>

                <div id="deliveryBox" style="background:#f0f7ff; padding:14px; border-radius:10px; border:1px solid #bae0ff; margin-bottom:18px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:10px;">
                        <strong style="font-size:13.5px; color:#0050b3;">🚚 Chagua Usafiri &amp; Pima Umbali Wako:</strong>
                        <button type="button" onclick="calcCustomerDistance()" style="background:#1677ff; color:white; border:none; padding:8px 13px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:12.5px;">
                            📍 Pima Umbali &amp; Nauli (GPS)
                        </button>
                    </div>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                        <select id="vehicleSelect" name="vehicle_type" onchange="recalcOrderCart()" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                            <option value="Bodaboda">🏍️ Bodaboda (Sahani 1-4)</option>
                            <option value="Bajaji">🛺 Bajaji (Mzigo wa Kati)</option>
                            <option value="Daladala">🚐 Daladala / Van (Oda Kubwa)</option>
                        </select>
                        <input type="text" name="delivery_address" placeholder="Mtaa / Nyumba / Eneo ulipo" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    </div>
                    <input type="hidden" name="distance_km" id="distKmInput" value="2.0">
                    <div id="farePreviewText" style="margin-top:8px; font-size:13px; font-weight:bold; color:#0050b3;">
                        Umbali wa makadirio: 2.0 km • Nauli ya Bodaboda: TZS 2,000
                    </div>
                </div>

                <h3>2. Chagua Vyakula &amp; Vinywaji (Bonyeza + Kuongeza Kwenye Kikapu)</h3>
                <div style="border:1px solid #e2e8f0; border-radius:10px; overflow:hidden; margin-bottom:18px;">
                    {menu_rows or '<p style="padding:15px; color:#7f8c8d;">Hakuna menyu iliyowekwa bado.</p>'}
                </div>

                <div style="background:#f0fdf4; border:2px solid #16a34a; padding:16px; border-radius:12px; margin-bottom:18px;">
                    <div style="font-size:12px; font-weight:800; color:#166534; text-transform:uppercase; margin-bottom:6px;">🛒 Kikapu Chako (Muhtasari wa Oda)</div>
                    <div id="cartItemsList" style="font-size:13px; color:#334155; margin-bottom:10px;">Bado hujachagua chakula chochote. Bonyeza <strong>+</strong> hapo juu.</div>
                    <div style="display:flex; justify-content:space-between; font-size:13.5px; border-top:1px dashed #86efac; padding-top:8px;">
                        <span>Jumla ya Vyakula: <strong id="foodSubtotalTxt">TZS 0</strong></span>
                        <span>Nauli ya Usafiri: <strong id="deliveryFeeTxt">TZS 2,000</strong></span>
                    </div>
                    <div style="font-size:20px; font-weight:900; color:#15803d; margin-top:8px; text-align:right;">
                        JUMLA KUU: <span id="grandTotalTxt">TZS 2,000</span>
                    </div>
                </div>

                <h3>3. Taarifa Zako &amp; Malipo</h3>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:10px; margin-bottom:14px;">
                    <input type="text" name="customer_name" placeholder="Jina Lako Kamili" required style="padding:11px; border:1px solid #ccc; border-radius:8px;">
                    <input type="tel" name="phone_number" placeholder="Namba ya Simu ya Malipo (07...)" required style="padding:11px; border:1px solid #ccc; border-radius:8px;">
                </div>

                <div id="tableFields" style="display:none; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:10px; margin-bottom:14px; background:#f8f9fa; padding:12px; border-radius:8px;">
                    <div><label style="font-size:12px;">Tarehe ya Kuja:</label><input type="date" name="visit_date" style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                    <div><label style="font-size:12px;">Saa ya Kuja:</label><input type="time" name="visit_time" value="19:00" style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                    <div><label style="font-size:12px;">Idadi ya Wageni:</label><input type="number" name="guests" value="2" min="1" style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                </div>

                <button type="submit" id="buyOrderBtn" style="width:100%; background:#16a34a; color:white; border:none; padding:15px; border-radius:10px; font-weight:900; font-size:16px; cursor:pointer;">
                    🛒 Buy &amp; Place Order (TZS 2,000)
                </button>
            </form>
        </div>

        <script>
        const REST_LAT = {r_lat};
        const REST_LNG = {r_lng};
        let currentMode = 'Delivery';

        function stepMenuQty(itemId, delta) {{
            const inp = document.getElementById('qty_input_' + itemId);
            if (!inp) return;
            const cur = parseInt(inp.value || '0', 10);
            inp.value = Math.max(0, Math.min(50, cur + delta));
            recalcOrderCart();
        }}

        function getCurrentDeliveryFare() {{
            if (currentMode !== 'Delivery') return 0;
            const km = parseFloat(document.getElementById('distKmInput').value || '2.0');
            const v = document.getElementById('vehicleSelect').value;
            let base = 2000, perKm = 800;
            if (v === 'Bajaji') {{ base = 3000; perKm = 1200; }}
            if (v === 'Daladala') {{ base = 5000; perKm = 1800; }}
            const extra = Math.max(0, km - 2.0);
            const fare = Math.round((base + extra * perKm) / 500) * 500;
            document.getElementById('farePreviewText').textContent =
                'Umbali: ' + km.toFixed(1) + ' km • Nauli ya ' + v + ': TZS ' + fare.toLocaleString();
            return fare;
        }}

        function recalcOrderCart() {{
            const inputs = document.querySelectorAll('.menu-qty-input');
            let foodSum = 0;
            let pickedHtml = [];
            inputs.forEach(function(inp) {{
                const q = parseInt(inp.value || '0', 10);
                const price = parseFloat(inp.getAttribute('data-price') || '0');
                const name = inp.getAttribute('data-name') || '';
                if (q > 0) {{
                    const sub = q * price;
                    foodSum += sub;
                    pickedHtml.push('• <strong>' + name + '</strong> x' + q + ' = TZS ' + sub.toLocaleString());
                }}
            }});
            const fare = getCurrentDeliveryFare();
            const grand = foodSum + fare;

            document.getElementById('cartItemsList').innerHTML = pickedHtml.length
                ? pickedHtml.join('<br>')
                : 'Bado hujachagua chakula chochote. Bonyeza <strong>+</strong> hapo juu.';
            document.getElementById('foodSubtotalTxt').textContent = 'TZS ' + foodSum.toLocaleString();
            document.getElementById('deliveryFeeTxt').textContent = 'TZS ' + fare.toLocaleString();
            document.getElementById('grandTotalTxt').textContent = 'TZS ' + grand.toLocaleString();
            document.getElementById('buyOrderBtn').textContent = '🛒 Buy & Place Order (TZS ' + grand.toLocaleString() + ')';
        }}

        function calcCustomerDistance() {{
            const txt = document.getElementById('farePreviewText');
            if (!navigator.geolocation) {{
                txt.textContent = 'Kivinjari hakina GPS. Nauli ya kawaida TZS 2,000 itatumika.';
                return;
            }}
            txt.textContent = 'Inapima umbali kutoka mgahawani...';
            navigator.geolocation.getCurrentPosition(function(pos) {{
                const lat2 = pos.coords.latitude;
                const lon2 = pos.coords.longitude;
                const R = 6371;
                const dLat = (lat2 - REST_LAT) * Math.PI / 180;
                const dLon = (lon2 - REST_LNG) * Math.PI / 180;
                const a = Math.sin(dLat/2)*Math.sin(dLat/2) +
                          Math.cos(REST_LAT*Math.PI/180)*Math.cos(lat2*Math.PI/180)*Math.sin(dLon/2)*Math.sin(dLon/2);
                const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
                const roadKm = Math.max(0.5, R * c * 1.25);
                document.getElementById('distKmInput').value = roadKm.toFixed(2);
                recalcOrderCart();
            }}, function() {{
                txt.textContent = '⚠️ Ruhusu GPS ili kupima umbali sahihi (sasa inatumia 2.0 km).';
            }});
        }}

        function toggleOrderMode(mode) {{
            currentMode = mode;
            document.getElementById('deliveryBox').style.display = (mode === 'Delivery') ? 'block' : 'none';
            document.getElementById('tableFields').style.display = (mode === 'Table Booking') ? 'grid' : 'none';
            recalcOrderCart();
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """

@app.post("/restaurant/{product_id}/order")
async def submit_restaurant_order(request: Request, product_id: int):
    form = await request.form()
    fulfillment_type = str(form.get("fulfillment_type") or "Delivery")
    vehicle_type = str(form.get("vehicle_type") or "Bodaboda")
    customer_name = str(form.get("customer_name") or "Mteja").strip()
    phone_number = str(form.get("phone_number") or "").strip()
    delivery_address = str(form.get("delivery_address") or "").strip()
    dist_km = float(form.get("distance_km") or 2.0)
    visit_date = str(form.get("visit_date") or "")
    visit_time = str(form.get("visit_time") or "")
    guests = str(form.get("guests") or "2")

    with Session(engine) as session:
        rest = session.get(Product, product_id)
        if not rest:
            return RedirectResponse("/", status_code=303)

        menu_items = session.exec(select(RestaurantMenuItem).where(RestaurantMenuItem.product_id == rest.id)).all()

        food_total = 0.0
        picked_lines = []
        for m in menu_items:
            qty_raw = form.get(f"qty_{m.id}")
            qty = int(qty_raw) if (qty_raw and str(qty_raw).isdigit()) else 0
            if qty > 0:
                sub = qty * float(m.price)
                food_total += sub
                picked_lines.append(f"{m.item_name} x{qty} (TZS {sub:,.0f})")

        if food_total <= 0 and fulfillment_type != "Table Booking":
            return HTMLResponse(
                "<script>alert('Tafadhali chagua angalau chakula kimoja kwenye menyu!'); window.history.back();</script>",
                status_code=400,
            )

        if food_total <= 0 and fulfillment_type == "Table Booking":
            food_total = 10000.0

        # Hesabu ya 10% Gophigo kwenye Chakula NA 10% Gophigo kwenye Nauli
        delivery_fare = _calc_transport_fare(dist_km, vehicle_type) if fulfillment_type == "Delivery" else 0.0
        food_gophigo_fee = round(food_total * 0.10, 2)
        food_partner_share = round(food_total - food_gophigo_fee, 2)
        adv_25 = round(food_partner_share * 0.25, 2)
        escrow_75 = round(food_partner_share - adv_25, 2)

        rider_gophigo_fee = round(delivery_fare * 0.10, 2)
        rider_90_share = round(delivery_fare - rider_gophigo_fee, 2)

        total_gophigo_fee = round(food_gophigo_fee + rider_gophigo_fee, 2)
        grand_total = round(food_total + delivery_fare, 2)

        ref_code = f"FOOD-{uuid.uuid4().hex[:6].upper()}"
        otp_pin = str(random.randint(1000, 9999))

        summary_txt = f"{fulfillment_type}: {', '.join(picked_lines) or 'Table Reservation'}"
        if fulfillment_type == "Table Booking":
            summary_txt += f" | Tarehe: {visit_date} Saa: {visit_time} ({guests} Wageni)"

        purchase = Purchase(
            author_id=rest.author_id,
            book_title=f"{rest.title} ({fulfillment_type})",
            format_bought="Restaurant",
            amount_paid=grand_total,
            gophigo_fee=total_gophigo_fee,
            partner_share=food_partner_share,
            reference=ref_code,
            status="pending",
            region=rest.region,
        )
        session.add(purchase)
        session.commit()
        session.refresh(purchase)

        session.execute(
            text(
                "UPDATE purchase SET fulfillment_type = :ft, vehicle_type = :vt, delivery_address = :da, "
                "order_details = :od, delivery_otp = :otp, delivery_fare = :df, rider_share = :rs, "
                "initial_partner_payout = :adv, escrow_held = :esc WHERE id = :pid"
            ),
            {
                "ft": fulfillment_type,
                "vt": vehicle_type,
                "da": delivery_address,
                "od": summary_txt,
                "otp": otp_pin,
                "df": delivery_fare,
                "rs": rider_90_share,
                "adv": adv_25,
                "esc": escrow_75,
                "pid": purchase.id,
            },
        )
        session.commit()

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        norm_phone = _normalize_tz_phone(phone_number)
        if snippe_key and norm_phone:
            import httpx
            try:
                httpx.post(
                    "https://api.snippe.sh/v1/payments",
                    json={
                        "payment_type": "mobile",
                        "details": {"amount": int(grand_total), "currency": "TZS"},
                        "phone_number": norm_phone,
                        "customer": {
                            "firstname": customer_name.split()[0],
                            "lastname": customer_name.split()[-1],
                            "email": "food@gophigo.co.tz",
                        },
                        "metadata": {"purchase_reference": ref_code},
                    },
                    headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                    timeout=15.0,
                )
            except Exception as e:
                print("Snippe Restaurant STK error:", e)

    return RedirectResponse(url=f"/track/{ref_code}", status_code=303)

@app.get("/track/{reference}", response_class=HTMLResponse)
def track_food_order(request: Request, reference: str):
    with Session(engine) as session:
        p = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
        if not p:
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Oda haikupatikana.</h2>{FOOTER}",
                status_code=404,
            )

        extra = session.execute(
            text(
                "SELECT fulfillment_type, vehicle_type, delivery_address, order_details, delivery_otp, "
                "rider_name, rider_phone, rider_lat, rider_lng, delivery_status, delivery_fare, rider_share FROM purchase WHERE id = :pid"
            ),
            {"pid": p.id},
        ).first()

        author = session.get(Author, p.author_id) if p.author_id else None
        rest_phone = ((author.payout_account if author else "") or (author.phone_number if author else "") or "")
        rest_wa = _normalize_tz_phone(rest_phone)

        f_type = (extra[0] if extra else "Delivery") or "Delivery"
        v_type = (extra[1] if extra else "Bodaboda") or "Bodaboda"
        addr = (extra[2] if extra else "-") or "-"
        details = (extra[3] if extra else p.book_title) or p.book_title
        otp_pin = (extra[4] if extra else "----") or "----"
        r_name = extra[5] if extra else None
        r_phone = extra[6] if extra else None
        r_lat = extra[7] if extra else None
        r_lng = extra[8] if extra else None
        d_status = (extra[9] if extra else "preparing") or "preparing"

        rider_card = ""
        if r_phone:
            r_wa = _normalize_tz_phone(r_phone)
            gps_line = (
                f'📍 GPS ya Dereva: <a href="https://maps.google.com/?q={r_lat},{r_lng}" target="_blank" style="color:#1677ff; font-weight:bold;">Fungua Ramani ({r_lat:.5f}, {r_lng:.5f})</a>'
                if (r_lat and r_lng)
                else "⏳ Dereva akibonyeza link yake, GPS itaonekana hapa live."
            )
            rider_card = (
                '<div style="background:#eef9f1; border:1px solid #b7e4c7; padding:14px; border-radius:10px; margin:14px 0;">'
                f'<strong>🏍️ Dereva Wako ({v_type}): {r_name}</strong>'
                f'<div style="font-size:13px; margin:6px 0;">{gps_line}</div>'
                '<div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:8px;">'
                f'<a href="tel:{r_phone}" style="background:#2c3e50; color:white; padding:7px 12px; border-radius:6px; text-decoration:none; font-size:12.5px; font-weight:bold;">📞 Piga Dereva</a>'
                f'<a href="https://wa.me/{r_wa}?text=Habari%20{r_name}%2C%20nafuatilia%20oda%20yangu%20{p.reference}" target="_blank" style="background:#25D366; color:white; padding:7px 12px; border-radius:6px; text-decoration:none; font-size:12.5px; font-weight:bold;">💬 WhatsApp Dereva</a>'
                '<button type="button" onclick="shareRiderGps()" style="background:#1677ff; color:white; border:none; padding:7px 12px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:12.5px;">📡 Mimi ni Dereva: Tuma GPS Yangu</button>'
                '</div></div>'
            )

        st_clean = str(getattr(p, "status", "") or "").strip().lower()
        is_order_paid = st_clean in ("paid", "completed", "success", "succeeded")
        if is_order_paid:
            pin_banner_html = (
                '<div id="pinBannerContainer" style="background:#f0f7ff; border:1.5px dashed #1677ff; padding:14px; border-radius:10px; text-align:center; margin:14px 0;">'
                '<div style="font-size:12px; color:#0050b3; font-weight:bold;">PIN YAKO YA SIRI YA MAPOKEZI (MPE DEREVA AKIFIKA TU):</div>'
                f'<div style="font-size:28px; font-weight:900; letter-spacing:6px; color:#003a8c; margin-top:4px;">{otp_pin}</div>'
                '</div>'
            )
        else:
            pin_banner_html = (
                '<div id="pinBannerContainer" style="background:#fffbeb; border:1.5px dashed #f59e0b; padding:14px; border-radius:10px; text-align:center; margin:14px 0;">'
                '<div style="font-size:12.5px; color:#92400e; font-weight:800;">🔒 PIN YA MAPOKEZI INATOKA BAADA YA MALIPO KUTHIBITISHWA</div>'
                f'<p style="font-size:12.5px; color:#78350f; margin:6px 0 0;">Kamilisha malipo kwenye simu yako (Kumbukumbu: <strong>{p.reference}</strong>) ili PIN yako ya mapokezi ifunguke.</p>'
                '</div>'
            )

        pin_verify_box = ""
        if d_status == "delivered":
            pin_verify_box = '<div style="background:#dcfce7; color:#166534; padding:14px; border-radius:10px; margin-top:16px; font-weight:bold;">🎉 Mzigo / chakula kimefika salama! Asante kwa kutumia Gophigo.</div>'

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Fuatilia Oda #{p.reference} — Gophigo</title>
        </head>
        <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
            {get_navbar(request)}
            <div style="max-width:640px; margin:30px auto; background:white; padding:24px; border-radius:14px; box-shadow:0 3px 14px rgba(0,0,0,0.08);">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                    <span style="background:#2c3e50; color:#f1c40f; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">ODA #{p.reference}</span>
                    <span style="background:#e67e22; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">Hali: {d_status.upper()}</span>
                </div>

                <h2 style="margin:12px 0 4px;">{p.book_title}</h2>
                <p style="color:#7f8c8d; font-size:13.5px; margin-top:0;">Jumla: <strong>TZS {float(p.amount_paid or 0):,.0f}</strong> • Mahali: {addr}</p>

                {pin_banner_html}

                <div style="background:#f8f9fa; padding:12px; border-radius:8px; font-size:13px; margin-bottom:12px;">
                    <strong>Maelezo:</strong> {details}
                </div>

                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <a href="tel:{rest_phone}" style="background:#2c3e50; color:white; padding:8px 14px; border-radius:7px; text-decoration:none; font-size:13px; font-weight:bold;">📞 Piga Mshirika</a>
                    <a href="https://wa.me/{rest_wa}?text=Habari%2C%20nafuatilia%20oda%20yangu%20%23{p.reference}" target="_blank" style="background:#25D366; color:white; padding:8px 14px; border-radius:7px; text-decoration:none; font-size:13px; font-weight:bold;">💬 WhatsApp Mshirika</a>
                </div>

                {rider_card}
                {pin_verify_box}
            </div>

            <script>
            (function() {{
                const isAlreadyPaid = {str(is_order_paid).lower()};
                if (!isAlreadyPaid) {{
                    let attempts = 0;
                    const maxAttempts = 60;
                    const timer = setInterval(async function() {{
                        attempts += 1;
                        if (attempts > maxAttempts) {{
                            clearInterval(timer);
                            return;
                        }}
                        try {{
                            const res = await fetch('/track/{p.reference}/status', {{ cache: 'no-store' }});
                            if (!res.ok) return;
                            const data = await res.json();
                            if (data.paid && data.otp_pin) {{
                                clearInterval(timer);
                                const box = document.getElementById('pinBannerContainer');
                                if (box) {{
                                    box.style.background = '#f0f7ff';
                                    box.style.borderColor = '#1677ff';
                                    box.innerHTML =
                                        '<div style="font-size:12px; color:#0050b3; font-weight:bold;">PIN YAKO YA SIRI YA MAPOKEZI (MPE DEREVA AKIFIKA TU):</div>' +
                                        '<div style="font-size:28px; font-weight:900; letter-spacing:6px; color:#003a8c; margin-top:4px;">' + data.otp_pin + '</div>';
                                }}
                            }}
                        }} catch (e) {{}}
                    }}, 3000);
                }}
            }})();

            function shareRiderGps() {{
                if (!navigator.geolocation) {{
                    alert('Simu haina GPS.');
                    return;
                }}
                navigator.geolocation.watchPosition(function(pos) {{
                    fetch('/track/{p.reference}/ping', {{
                        method: 'POST',
                        headers: {{'Content-Type': 'application/json'}},
                        body: JSON.stringify({{lat: pos.coords.latitude, lng: pos.coords.longitude}})
                    }});
                }});
                alert('✅ GPS yako imeunganishwa! Mteja sasa anakuona unavyosogea.');
            }}
            </script>
            {FOOTER}
        </body>
        </html>
        """

@app.post("/track/{reference}/ping")
async def update_rider_gps_ping(reference: str, request: Request):
    data = await request.json()
    lat = float(data.get("lat") or 0)
    lng = float(data.get("lng") or 0)
    if lat and lng:
        with Session(engine) as session:
            session.execute(
                text("UPDATE purchase SET rider_lat = :lat, rider_lng = :lng WHERE reference = :ref"),
                {"lat": lat, "lng": lng, "ref": reference},
            )
            session.commit()
    return JSONResponse({"ok": True})


@app.post("/track/{reference}/confirm-pin")
def confirm_delivery_pin(reference: str, otp_pin: str = Form(...)):
    with Session(engine) as session:
        p = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
        if not p:
            return RedirectResponse("/", status_code=303)

        row = session.execute(
            text("SELECT delivery_otp FROM purchase WHERE id = :pid"),
            {"pid": p.id},
        ).first()
        saved_otp = (row[0] if row else "") or ""

        if saved_otp and otp_pin.strip() == saved_otp.strip():
            session.execute(
                text("UPDATE purchase SET delivery_status = 'delivered', escrow_held = 0 WHERE id = :pid"),
                {"pid": p.id},
            )
            p.status = "paid"
            session.add(p)
            session.commit()
            return RedirectResponse(url=f"/track/{reference}", status_code=303)

    return HTMLResponse(
        "<script>alert('❌ PIN uliyoingiza si sahihi! Muulize mteja tarakimu 4 zilizo kwenye skrini yake.'); window.history.back();</script>",
        status_code=400,
    )


# --- ADMIN: APPROVE RESTAURANTS ---

@app.get("/admin/restaurants", response_class=HTMLResponse)
def admin_manage_restaurants(request: Request):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        restaurants = session.exec(
            select(Product).where(Product.category == "Restaurant").order_by(Product.id.desc())
        ).all()

        rows = ""
        for r in restaurants:
            menu_items = session.exec(select(RestaurantMenuItem).where(RestaurantMenuItem.product_id == r.id)).all()
            menu_txt = ", ".join([f"{m.item_name} ({m.price:,.0f})" for m in menu_items]) or "-"
            pics = json.loads(r.gallery_images or "[]")
            pay_info = f"{r.payout_method or '-'}: {r.payout_account or '-'}"
            st_color = "#27ae60" if r.status == "Approved" else ("#e74c3c" if r.status == "Rejected" else "#e67e22")
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <strong>{r.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d;">📸 Picha {len(pics)} • 💳 {pay_info} • <span style="color:{st_color}; font-weight:bold;">{r.status}</span></div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{r.region} ({r.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-size:12.5px;">{menu_txt}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <form action="/admin/restaurants/approve/{r.id}" method="POST" style="margin:0;">
                            <button type="submit" style="background:#27ae60; color:white; border:none; padding:6px 12px; border-radius:5px; font-weight:bold; cursor:pointer; font-size:12px;">✅ Approve</button>
                        </form>
                        <form action="/admin/restaurants/reject/{r.id}" method="POST" style="margin:0;">
                            <button type="submit" style="background:#e74c3c; color:white; border:none; padding:6px 12px; border-radius:5px; font-weight:bold; cursor:pointer; font-size:12px;">❌ Reject</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Admin — Migahawa (Restaurants)</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
    {get_navbar(request)}
    <div style="max-width:960px; margin:30px auto; padding:0 15px;">
     <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h2 style="margin-top:0; color:#2c3e50;">🍽️ Simamia Migahawa (Restaurants &amp; Delivery)</h2>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Mgahawa &amp; Lipa Namba</th>
                            <th style="padding:10px;">Mahali</th>
                            <th style="padding:10px;">Menyu</th>
                            <th style="padding:10px;">Hatua (Approve / Reject)</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center;">Hakuna mgahawa bado.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/admin/restaurants/approve/{product_id}")
def admin_approve_restaurant(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        rest = session.get(Product, product_id)
        if rest:
            rest.status = "Approved"
            session.add(rest)
            session.commit()
    return RedirectResponse(url="/admin/restaurants", status_code=303)


@app.post("/admin/restaurants/reject/{product_id}")
def admin_reject_restaurant(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        rest = session.get(Product, product_id)
        if rest:
            rest.status = "Rejected"
            session.add(rest)
            session.commit()
    return RedirectResponse(url="/admin/restaurants", status_code=303)
def _generate_bus_seat_labels(total_seats: int = 45) -> list[str]:
    """Inatengeneza namba za viti vya basi (mfano: 1A, 1B, 1C, 1D ...) kulingana na ukubwa wa basi."""
    cols = ["A", "B", "C", "D"]
    labels: list[str] = []
    seat_count = max(12, min(80, int(total_seats or 45)))
    row_num = 1
    while len(labels) < seat_count:
        for col in cols:
            if len(labels) >= seat_count:
                break
            labels.append(f"{row_num}{col}")
        row_num += 1
    return labels

@app.get("/author/buses", response_class=HTMLResponse)
def author_manage_buses(request: Request, check_bus_id: int = 0, check_date: str = ""):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/buses", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/buses", status_code=303)

        buses = session.exec(
            select(Product).where(Product.author_id == author.id, Product.category == "Bus")
        ).all()

        bus_opts = ""
        rows = ""
        for b in buses:
            meta = session.execute(
                text("SELECT route_from, route_to, departure_time, total_seats FROM product WHERE id = :pid"),
                {"pid": b.id},
            ).first()
            r_from = (meta[0] if meta else "-") or "-"
            r_to = (meta[1] if meta else "-") or "-"
            dep_t = (meta[2] if meta else "06:00") or "06:00"
            t_seats = int((meta[3] if meta else 45) or 45)
            bus_opts += f'<option value="{b.id}" {"selected" if b.id == check_bus_id else ""}>{b.title}: {r_from} ➔ {r_to} ({dep_t})</option>'
            pics = json.loads(b.gallery_images or "[]")
            st_color = "#27ae60" if b.status == "Approved" else "#e67e22"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <strong>{b.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d;">📸 Picha {len(pics)} • 💺 Viti {t_seats} • ⏰ Saa {dep_t}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{r_from} ➔ {r_to}</strong></td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-weight:bold;">TZS {b.price:,.0f}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><span style="color:{st_color}; font-weight:bold;">{b.status}</span></td>
            </tr>
            """

        # Orodha ya viti vilivyofungwa kwa basi & tarehe iliyochaguliwa
        seat_sync_grid = ""
        if buses:
            active_bus_id = check_bus_id if check_bus_id else buses[0].id
            active_date = check_date if check_date else datetime.now().strftime("%Y-%m-%d")
            s_meta = session.execute(text("SELECT total_seats FROM product WHERE id = :pid"), {"pid": active_bus_id}).first()
            seat_count = int((s_meta[0] if s_meta else 45) or 45)
            all_labels = _generate_bus_seat_labels(seat_count)

            holds = session.exec(
                select(BusSeatHold).where(
                    BusSeatHold.product_id == active_bus_id,
                    BusSeatHold.travel_date == active_date,
                )
            ).all()
            hold_map = {h.seat_number: h for h in holds}

            boxes = ""
            for lbl in all_labels:
                h = hold_map.get(lbl)
                if h:
                    bg = "#2980b9" if h.source == "gophigo" else "#e74c3c"
                    tag = "Gophigo" if h.source == "gophigo" else "Stendi"
                    boxes += f"""
                    <form action="/author/buses/unblock-seat/{h.id}" method="POST" style="margin:0;">
                        <input type="hidden" name="bus_id" value="{active_bus_id}">
                        <input type="hidden" name="travel_date" value="{active_date}">
                        <button type="submit" title="Bonyeza kufungua kiti {lbl} ({tag})" style="width:100%; background:{bg}; color:white; border:none; padding:7px 4px; border-radius:6px; font-weight:bold; font-size:11.5px; cursor:pointer;">
                            {lbl}<br><span style="font-size:9px;">{tag}</span>
                        </button>
                    </form>
                    """
                else:
                    boxes += f"""
                    <form action="/author/buses/block-seat" method="POST" style="margin:0;">
                        <input type="hidden" name="product_id" value="{active_bus_id}">
                        <input type="hidden" name="travel_date" value="{active_date}">
                        <input type="hidden" name="seat_number" value="{lbl}">
                        <button type="submit" title="Bonyeza kufunga kiti {lbl} (Kimeuzwa Stendi)" style="width:100%; background:#27ae60; color:white; border:none; padding:7px 4px; border-radius:6px; font-weight:bold; font-size:11.5px; cursor:pointer;">
                            {lbl}<br><span style="font-size:9px;">Wazi</span>
                        </button>
                    </form>
                    """

            seat_sync_grid = f"""
            <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px; border-left:4px solid #e74c3c;">
                <h3 style="margin:0 0 6px;">💺 Usawazishaji wa Viti (Gophigo + Tiketi za Stendi / Ofisini)</h3>
                <p style="color:#7f8c8d; font-size:13px; margin-top:0;">Bonyeza kiti cha <strong>Kijani (Wazi)</strong> kukifunga kama abiria amekata tiketi ofisini kwako (bure, hakuna kamisheni). Viti vya <strong>Bluu</strong> vimeuzwa na Gophigo.</p>
                <form method="GET" action="/author/buses" style="display:flex; gap:10px; flex-wrap:wrap; margin-bottom:14px;">
                    <select name="check_bus_id" style="padding:9px; border:1px solid #ccc; border-radius:6px;">{bus_opts}</select>
                    <input type="date" name="check_date" value="{active_date}" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                    <button type="submit" style="background:#2c3e50; color:white; border:none; padding:9px 15px; border-radius:6px; font-weight:bold; cursor:pointer;">🔄 Onyesha Viti vya Tarehe Hii</button>
                </form>
                <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(58px, 1fr)); gap:7px; max-width:520px; background:#f8f9fa; padding:12px; border-radius:10px;">
                    {boxes}
                </div>
            </div>
            """

        saved_phone = author.payout_account or author.phone_number or ""
        saved_name = author.payout_account_name or author.fullname or ""

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Mabasi &amp; Viti — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:980px; margin:30px auto; padding:0 15px;">

            {seat_sync_grid}

            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <h2 style="margin:0 0 6px; color:#2c3e50;">🚌 Sajili Basi &amp; Ruti ya Safari (Intercity Bus)</h2>
                <form action="/author/buses/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(185px, 1fr)); gap:10px; margin-top:14px;">
                    <input type="text" name="title" placeholder="Jina la Basi (mfano: Gophigo Luxury Coach)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="route_from" placeholder="Linatoka Wapi (mfano: Dar es Salaam)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="route_to" placeholder="Linakwenda Wapi (mfano: Kigoma)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <div><label style="font-size:11px;">Muda wa Kuondoka:</label><input type="time" name="departure_time" value="06:00" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                    <input type="number" name="price" placeholder="Nauli TZS (mfano: 65000)" min="2000" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="total_seats" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="45">Basi la Viti 45 (2x2)</option>
                        <option value="52">Basi la Viti 52</option>
                        <option value="60">Basi la Viti 60</option>
                        <option value="32">Coaster / Mini-Bus (Viti 32)</option>
                    </select>

                    <div style="grid-column: 1 / -1; background:#f8f9fa; padding:12px; border-radius:8px; border:1px solid #e1e8ed;">
                        <strong style="font-size:13px; display:block; margin-bottom:8px;">💳 Lipa Namba / Akaunti ya Kupokea Nauli:</strong>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select name="payout_method" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                                <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                                <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas</option>
                                <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                                <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                                <option value="Simu - M-Pesa">Simu - M-Pesa</option>
                                <option value="Benki - CRDB">Benki - CRDB</option>
                                <option value="Benki - NMB">Benki - NMB</option>
                            </select>
                            <input type="text" name="payout_account" value="{saved_phone}" placeholder="Lipa Namba / Simu / Akaunti" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                            <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Mpokeaji" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#fff5f5; padding:14px; border-radius:8px; border:1.5px dashed #e74c3c;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <label style="font-size:13px; font-weight:bold;">📸 Picha za Basi (Angalau 3 — Nje, Viti vya Ndani, Mizigo):</label>
                            <span id="busCounterBadge" style="background:#e74c3c; color:white; padding:4px 10px; border-radius:12px; font-size:12px; font-weight:bold;">Picha: 0 (Zinahitajika 3+)</span>
                        </div>
                        <input type="file" id="busHiddenPhotos" name="photos" accept="image/*" multiple style="display:none;">
                        <input type="file" id="busPickerBtn" accept="image/*" multiple style="display:none;">
                        <button type="button" onclick="document.getElementById('busPickerBtn').click()" style="background:#e74c3c; color:white; border:none; padding:9px 16px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:13px;">+ Chagua Picha (3+)</button>
                        <div id="busPreviewGrid" style="display:flex; flex-wrap:wrap; gap:10px; margin-top:10px;"></div>
                    </div>

                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:12px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1; font-size:15px;">Hifadhi Basi Langu</button>
                </form>
            </div>

            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h3 style="margin-top:0;">Mabasi Yako Yaliyosajiliwa</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:10px;">Basi</th><th style="padding:10px;">Ruti</th><th style="padding:10px;">Nauli</th><th style="padding:10px;">Hali</th></tr></thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center; color:#7f8c8d;">Bado hujasajili basi lolote.</td></tr>'}</tbody>
                </table>
            </div>
        </div>

        <script>
        (function() {{
            const picker = document.getElementById('busPickerBtn');
            const hiddenInput = document.getElementById('busHiddenPhotos');
            const grid = document.getElementById('busPreviewGrid');
            const badge = document.getElementById('busCounterBadge');
            let filesArr = [];
            function render() {{
                const dt = new DataTransfer();
                filesArr.forEach(f => dt.items.add(f));
                hiddenInput.files = dt.files;
                badge.style.background = filesArr.length >= 3 ? '#27ae60' : '#e74c3c';
                badge.textContent = filesArr.length >= 3 ? '✅ Picha: ' + filesArr.length + ' (Tayari!)' : 'Picha: ' + filesArr.length + ' (Zinahitajika 3+)';
                grid.innerHTML = '';
                filesArr.forEach((file, idx) => {{
                    const d = document.createElement('div');
                    d.style.cssText = 'position:relative; width:82px; height:82px; border-radius:8px; overflow:hidden; border:1px solid #ccc;';
                    d.innerHTML = '<img src="' + URL.createObjectURL(file) + '" style="width:100%; height:100%; object-fit:cover;"><button type="button" style="position:absolute; top:2px; right:2px; background:#e74c3c; color:white; border:none; width:19px; height:19px; border-radius:50%; cursor:pointer; font-size:11px;">✕</button>';
                    d.querySelector('button').onclick = () => {{ filesArr.splice(idx, 1); render(); }};
                    grid.appendChild(d);
                }});
            }}
            picker.addEventListener('change', () => {{
                Array.from(picker.files).forEach(f => {{ if (filesArr.length < 8) filesArr.push(f); }});
                picker.value = '';
                render();
            }});
        }})();
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/author/buses/block-seat")
def author_block_bus_seat(
    request: Request,
    product_id: int = Form(...),
    travel_date: str = Form(...),
    seat_number: str = Form(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        existing = session.exec(
            select(BusSeatHold).where(
                BusSeatHold.product_id == product_id,
                BusSeatHold.travel_date == travel_date,
                BusSeatHold.seat_number == seat_number,
            )
        ).first()
        if not existing:
            session.add(
                BusSeatHold(
                    product_id=product_id,
                    travel_date=travel_date,
                    seat_number=seat_number,
                    source="walk_in",
                    passenger_name="Stendi / Ofisini",
                )
            )
            session.commit()
    return RedirectResponse(url=f"/author/buses?check_bus_id={product_id}&check_date={travel_date}", status_code=303)


@app.post("/author/buses/unblock-seat/{hold_id}")
def author_unblock_bus_seat(
    request: Request,
    hold_id: int,
    bus_id: int = Form(0),
    travel_date: str = Form(""),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        h = session.get(BusSeatHold, hold_id)
        if h:
            session.delete(h)
            session.commit()
    return RedirectResponse(url=f"/author/buses?check_bus_id={bus_id}&check_date={travel_date}", status_code=303)


@app.post("/author/buses/add")
async def author_add_bus(
    request: Request,
    title: str = Form(...),
    route_from: str = Form(...),
    route_to: str = Form(...),
    departure_time: str = Form("06:00"),
    price: float = Form(...),
    total_seats: int = Form(45),
    payout_method: str = Form(...),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    photos: list[UploadFile] = File(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/buses", status_code=303)

    valid_photos = [p for p in photos if p.filename]
    if len(valid_photos) < 3:
        return HTMLResponse("<script>alert('Pakia picha zisizopungua 3 za basi!'); window.history.back();</script>", status_code=400)

    uploaded_urls = []
    for photo in valid_photos[:8]:
        up = cloudinary.uploader.upload(photo.file, folder="gophigo_buses", resource_type="image")
        if up.get("secure_url"):
            uploaded_urls.append(up["secure_url"])

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        bus = Product(
            author_id=author.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category="Bus",
            price=price,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=route_from.strip().title(),
            region_code="DAR",
            district=route_to.strip().title(),
            payout_method=payout_method.strip(),
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip().title(),
            product_code=f"BUS-{uuid.uuid4().hex[:6].upper()}",
            status="Draft",
        )
        session.add(bus)
        session.commit()
        session.refresh(bus)
        session.execute(
            text(
                "UPDATE product SET route_from = :rf, route_to = :rt, departure_time = :dt, total_seats = :ts WHERE id = :pid"
            ),
            {
                "rf": route_from.strip().title(),
                "rt": route_to.strip().title(),
                "dt": departure_time,
                "ts": total_seats,
                "pid": bus.id,
            },
        )
        session.commit()

    return RedirectResponse(url="/author/buses", status_code=303)


# --- CUSTOMER: PICK SEAT ON INTERACTIVE BUS SEAT MAP & PAY ---

@app.get("/bus/{product_id}", response_class=HTMLResponse)
def view_bus_seat_map(request: Request, product_id: int, travel_date: str = ""):
    active_date = travel_date if travel_date else datetime.now().strftime("%Y-%m-%d")
    with Session(engine) as session:
        bus = session.get(Product, product_id)
        if not bus or bus.category != "Bus":
            return HTMLResponse(f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Basi halikupatikana.</h2>{FOOTER}", status_code=404)

        meta = session.execute(
            text("SELECT route_from, route_to, departure_time, total_seats FROM product WHERE id = :pid"),
            {"pid": bus.id},
        ).first()
        r_from = (meta[0] if meta else bus.region) or bus.region
        r_to = (meta[1] if meta else bus.district) or bus.district
        dep_t = (meta[2] if meta else "06:00") or "06:00"
        t_seats = int((meta[3] if meta else 45) or 45)

        pics = json.loads(bus.gallery_images or "[]") or ([bus.cover_image] if bus.cover_image else [])
        gallery_html = "".join([f'<img src="{u}" style="width:100%; height:185px; object-fit:cover; border-radius:10px;">' for u in pics])

        holds = session.exec(
            select(BusSeatHold).where(BusSeatHold.product_id == bus.id, BusSeatHold.travel_date == active_date)
        ).all()
        taken_set = {h.seat_number for h in holds}

        seat_buttons = ""
        for lbl in _generate_bus_seat_labels(t_seats):
            if lbl in taken_set:
                seat_buttons += f'<div style="background:#e74c3c; color:white; padding:9px 4px; border-radius:6px; text-align:center; font-size:12px; font-weight:bold; opacity:0.85;">{lbl}<br><span style="font-size:9px;">Imejaa</span></div>'
            else:
                seat_buttons += f"""
                <label style="background:#27ae60; color:white; padding:9px 4px; border-radius:6px; text-align:center; font-size:12px; font-weight:bold; cursor:pointer; display:block;">
                    <input type="checkbox" name="seats" value="{lbl}" onchange="updateSeatSummary()" style="margin-bottom:2px;"><br>{lbl}
                </label>
                """

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{bus.title}: {r_from} ➔ {r_to}</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:900px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <span style="background:#e74c3c; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">🚌 INTERCITY BUS • KUONDOKA SAA {dep_t}</span>
                <h1 style="margin:10px 0 4px;">{bus.title}: {r_from} ➔ {r_to}</h1>
                <p style="color:#7f8c8d; margin:0 0 14px;">Nauli: <strong>TZS {bus.price:,.0f} / kiti</strong></p>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px;">{gallery_html}</div>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">1. Chagua Tarehe ya Safari</h3>
                <form method="GET" action="/bus/{bus.id}" style="display:flex; gap:10px; flex-wrap:wrap; margin-bottom:18px;">
                    <input type="date" name="travel_date" value="{active_date}" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                    <button type="submit" style="background:#2c3e50; color:white; border:none; padding:10px 16px; border-radius:8px; font-weight:bold; cursor:pointer;">🔍 Onyesha Viti vya Tarehe Hii</button>
                </form>

                <form action="/bus/{bus.id}/book" method="POST">
                    <input type="hidden" name="travel_date" value="{active_date}">
                    <h3>2. Chagua Viti (🟢 Kijani = Wazi | 🔴 Nyekundu = Imejaa)</h3>
                    <div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:8px; max-width:360px; background:#f8f9fa; padding:14px; border-radius:10px; border:1px solid #e1e8ed; margin-bottom:16px;">
                        {seat_buttons}
                    </div>

                    <div id="seatSummaryBox" style="background:#eef9f1; padding:12px; border-radius:8px; font-weight:bold; color:#1b4332; margin-bottom:14px;">
                        Viti ulivyochagua: Hakuna • Jumla: TZS 0
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-bottom:14px;">
                        <input type="text" name="customer_name" placeholder="Jina Kamili la Abiria" required style="padding:11px; border:1px solid #ccc; border-radius:8px;">
                        <input type="tel" name="phone_number" placeholder="Namba ya Simu (07...)" required style="padding:11px; border:1px solid #ccc; border-radius:8px;">
                    </div>

                    <button type="submit" style="width:100%; background:#27ae60; color:white; border:none; padding:13px; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer;">
                        🎫 Lipia &amp; Pata Tiketi ya Basi Sasa
                    </button>
                </form>
            </div>
        </div>

        <script>
        const SEAT_PRICE = {float(bus.price)};
        function updateSeatSummary() {{
            const checked = Array.from(document.querySelectorAll('input[name="seats"]:checked')).map(el => el.value);
            const total = checked.length * SEAT_PRICE;
            document.getElementById('seatSummaryBox').textContent =
                'Viti ulivyochagua: ' + (checked.length ? checked.join(', ') : 'Hakuna') + ' • Jumla: TZS ' + total.toLocaleString();
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/bus/{product_id}/book")
async def submit_bus_ticket(request: Request, product_id: int):
    form = await request.form()
    travel_date = str(form.get("travel_date") or "")
    customer_name = str(form.get("customer_name") or "Abiria").strip()
    phone_number = str(form.get("phone_number") or "").strip()
    picked_seats = [str(s).strip() for s in form.getlist("seats") if str(s).strip()]

    if not picked_seats:
        return HTMLResponse("<script>alert('Tafadhali chagua angalau kiti kimoja!'); window.history.back();</script>", status_code=400)

    with Session(engine) as session:
        bus = session.get(Product, product_id)
        if not bus:
            return RedirectResponse("/", status_code=303)

        # Hakikisha hakuna kiti kilichowahi kuchukuliwa sekunde hiyohiyo
        conflict = session.exec(
            select(BusSeatHold).where(
                BusSeatHold.product_id == bus.id,
                BusSeatHold.travel_date == travel_date,
                BusSeatHold.seat_number.in_(picked_seats),
            )
        ).first()
        if conflict:
            return HTMLResponse(
                f"<script>alert('Samahani, kiti {conflict.seat_number} kimeshachukuliwa! Chagua kiti kingine.'); window.history.back();</script>",
                status_code=400,
            )

        total = len(picked_seats) * float(bus.price)
        fee = round(total * 0.10, 2)
        share = round(total - fee, 2)
        ref = f"BUS-{uuid.uuid4().hex[:6].upper()}"
        seats_str = ", ".join(picked_seats)

        p = Purchase(
            author_id=bus.author_id,
            book_title=f"{bus.title} ({travel_date}) — Viti: {seats_str}",
            format_bought="Bus",
            amount_paid=total,
            gophigo_fee=fee,
            partner_share=share,
            reference=ref,
            status="pending",
            region=bus.region,
        )
        session.add(p)
        session.commit()
        session.refresh(p)
        session.execute(
            text("UPDATE purchase SET product_id = :pid, event_date = :dt, seat_numbers = :sn, ticket_code = :tc WHERE id = :id"),
            {"pid": bus.id, "dt": travel_date, "sn": seats_str, "tc": ref, "id": p.id},
        )

        for s_lbl in picked_seats:
            session.add(
                BusSeatHold(
                    product_id=bus.id,
                    travel_date=travel_date,
                    seat_number=s_lbl,
                    source="gophigo",
                    passenger_name=customer_name,
                    purchase_ref=ref,
                )
            )
        session.commit()

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        norm_phone = _normalize_tz_phone(phone_number)
        if snippe_key and norm_phone:
            import httpx
            try:
                httpx.post(
                    "https://api.snippe.sh/v1/payments",
                    json={
                        "payment_type": "mobile",
                        "details": {"amount": int(total), "currency": "TZS"},
                        "phone_number": norm_phone,
                        "customer": {"firstname": customer_name.split()[0], "lastname": customer_name.split()[-1], "email": "bus@gophigo.co.tz"},
                        "metadata": {"purchase_reference": ref},
                    },
                    headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                    timeout=15.0,
                )
            except Exception as e:
                print("Snippe Bus error:", e)

    return HTMLResponse(
        f"{get_navbar(request)}<div style='max-width:540px; margin:40px auto; background:white; padding:26px; border-radius:14px; text-align:center; box-shadow:0 3px 12px rgba(0,0,0,0.08);'>"
        f"<h2 style='color:#27ae60;'>🎫 Tiketi Yako ya Basi Imehifadhiwa!</h2>"
        f"<div style='background:#f0f7ff; border:2px dashed #1677ff; padding:14px; border-radius:10px; margin:14px 0;'>"
        f"<div style='font-size:12px; color:#0050b3;'>NAMBA YA TIKETI &amp; VITI:</div>"
        f"<div style='font-size:24px; font-weight:900; color:#003a8c;'>{ref} • Viti: {seats_str}</div></div>"
        f"<p><strong>{bus.title}</strong> • Tarehe: <strong>{travel_date}</strong> • Jumla: <strong>TZS {total:,.0f}</strong></p>"
        f"<a href='/' style='display:inline-block; margin-top:10px; background:#2c3e50; color:white; padding:10px 20px; border-radius:8px; text-decoration:none;'>Rudi Sokoni</a></div>{FOOTER}"
    )

# ==============================================================================
# HALLS, FUN & PARKS, AND UNIFIED AVAILABILITY SYNC (GOPHIGO + WALK-IN BLOCKS)
# ==============================================================================
def _parse_iso_date_safe(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    s = str(val).strip()[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    return start_a <= end_b and end_a >= start_b


def get_unavailable_units_for_range(
    session: Session,
    product_id: int,
    check_in_str: str,
    check_out_str: str = "",
    room_id: Optional[int] = None,
) -> int:
    """
    Inarudisha idadi ya vyumba/kumbi zisizopatikana (Gophigo bookings + Walk-in blocks)
    kwa tarehe au kipindi kilichochaguliwa.
    """
    d_start = _parse_iso_date_safe(check_in_str)
    if not d_start:
        return 0
    d_end = _parse_iso_date_safe(check_out_str) or d_start
    if d_end < d_start:
        d_end = d_start

    # Kwa vyumba vya kulala (check_in -> check_out), usiku wa mwisho wa kutoka (check_out) si usiku wa kulala
    # ila kwa Hall (tarehe ya tukio), siku nzima ya d_start hadi d_end inafungwa.
    is_stay_night_range = bool(check_out_str and _parse_iso_date_safe(check_out_str) and _parse_iso_date_safe(check_out_str) > d_start)
    effective_end = (d_end - timedelta(days=1)) if is_stay_night_range else d_end

    # 1. Oda / Booking za Gophigo
    query = select(Purchase).where(
        Purchase.status.in_(["paid", "pending", "deposit_paid", "partially_paid"])
    )
    all_p = session.exec(query).all()
    gophigo_units = 0

    for p in all_p:
        p_row = session.execute(
            text("SELECT product_id, event_date FROM purchase WHERE id = :pid"),
            {"pid": p.id},
        ).first()
        p_prod_id = p_row[0] if p_row else None
        ev_dt_str = p_row[1] if p_row else None

        if p_prod_id != product_id:
            continue
        if room_id is not None and getattr(p, "room_id", None) not in (None, room_id):
            continue

        p_start = _parse_iso_date_safe(getattr(p, "check_in_date", None) or ev_dt_str)
        if not p_start:
            continue
        p_out = _parse_iso_date_safe(getattr(p, "check_out_date", None))
        if p_out and p_out > p_start:
            p_end = p_out - timedelta(days=1)
        else:
            p_end = p_start

        if _dates_overlap(d_start, effective_end, p_start, p_end):
            qty = int(getattr(p, "rooms_booked", None) or 1)
            gophigo_units += max(1, qty)

    # 2. Tarehe zilizofungwa na Partner nje ya Gophigo (Walk-in / Offline)
    blocks = session.exec(
        select(AvailabilityBlock).where(AvailabilityBlock.product_id == product_id)
    ).all()
    walkin_units = 0

    for blk in blocks:
        if room_id is not None and blk.room_id not in (None, room_id):
            continue
        b_start = _parse_iso_date_safe(blk.start_date)
        b_end = _parse_iso_date_safe(blk.end_date) or b_start
        if b_start and b_end and _dates_overlap(d_start, effective_end, b_start, b_end):
            walkin_units += int(blk.units_blocked or 1)

    return gophigo_units + walkin_units
def _get_booked_units_for_date(session: Session, product_id: int, target_date: str, room_id: Optional[int] = None) -> int:
    if not target_date:
        return 0
    # 1. Mauzo yaliyofanywa kupitia Gophigo kwa tarehe hiyo
    gophigo_rows = session.execute(
        text(
            "SELECT COUNT(*) FROM purchase WHERE product_id = :pid AND event_date = :dt "
            "AND status IN ('paid', 'pending', 'deposit_paid')"
        ),
        {"pid": product_id, "dt": target_date},
    ).first()
    gophigo_count = int(gophigo_rows[0] if gophigo_rows else 0)

    # 2. Vyumba/Kumbi zilizofungwa na mmiliki mwenyewe (Walk-in / Offline)
    blocks = session.exec(
        select(AvailabilityBlock).where(
            AvailabilityBlock.product_id == product_id,
            AvailabilityBlock.start_date <= target_date,
            AvailabilityBlock.end_date >= target_date,
        )
    ).all()
    walkin_count = 0
    for b in blocks:
        if room_id is None or b.room_id is None or b.room_id == room_id:
            walkin_count += int(b.units_blocked or 1)

    return gophigo_count + walkin_count


# --- PARTNER: MANAGE HALLS & WALK-IN CALENDAR SYNC ---

@app.get("/author/halls", response_class=HTMLResponse)
def author_manage_halls(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/halls", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/halls", status_code=303)

        syncable_props = session.exec(
            select(Product).where(
                Product.author_id == author.id,
                Product.category.in_(["Hall", "Hotel", "Apartment"]),
            )
        ).all()
        sync_options = "".join(
            [f'<option value="{p.id}">[{p.category}] {p.title} ({p.district or p.region})</option>' for p in syncable_props]
        )

        halls = [p for p in syncable_props if p.category == "Hall"]
        rows = ""
        for h in halls:
            cap_row = session.execute(
                text("SELECT hall_capacity, deposit_percent FROM product WHERE id = :pid"),
                {"pid": h.id},
            ).first()
            cap = int((cap_row[0] if cap_row else 0) or 0)
            dep = int((cap_row[1] if cap_row else 30) or 30)
            pics = json.loads(h.gallery_images or "[]")
            st_color = "#27ae60" if h.status == "Approved" else ("#e74c3c" if h.status == "Rejected" else "#e67e22")
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <strong>{h.title}</strong>
                    <div style="font-size:11px; color:#7f8c8d;">📸 Picha {len(pics)} • 👥 Watu {cap} • Kianzio {dep}%</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{h.region} ({h.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-weight:bold;">TZS {h.price:,.0f} / siku</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <div style="color:{st_color}; font-weight:bold; margin-bottom:6px;">{h.status}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <a href="/author/halls/edit/{h.id}" style="background:#2980b9; color:white; padding:5px 10px; border-radius:5px; text-decoration:none; font-size:11.5px; font-weight:bold;">✏️ Edit Ukumbi</a>
                        <form action="/author/halls/delete/{h.id}" method="POST" onsubmit="return confirm('Una uhakika unataka kufuta ukumbi huu?');" style="margin:0;">
                            <button type="submit" style="background:#e74c3c; color:white; border:none; padding:5px 9px; border-radius:5px; font-size:11.5px; font-weight:bold; cursor:pointer;">🗑️ Futa</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

        blocks = session.exec(
            select(AvailabilityBlock)
            .where(AvailabilityBlock.product_id.in_([p.id for p in syncable_props] or [0]))
            .order_by(AvailabilityBlock.start_date.desc())
        ).all()
        prop_map = {p.id: p.title for p in syncable_props}
        block_rows = ""
        for b in blocks[:25]:
            block_rows += f"""
            <tr>
                <td style="padding:8px; border-bottom:1px solid #eee;"><strong>{prop_map.get(b.product_id, '-')}</strong></td>
                <td style="padding:8px; border-bottom:1px solid #eee;">{b.start_date} hadi {b.end_date}</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">Vyumba/Nafasi: {b.units_blocked} ({b.note or 'Walk-in'})</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">
                    <form action="/author/availability/unblock/{b.id}" method="POST" style="margin:0;">
                        <button type="submit" style="background:#e74c3c; color:white; border:none; padding:4px 9px; border-radius:4px; cursor:pointer; font-size:11.5px;">🔓 Fungua Tena</button>
                    </form>
                </td>
            </tr>
            """

        saved_phone = author.payout_account or author.phone_number or ""
        saved_name = author.payout_account_name or author.fullname or ""

    region_options = "".join(
        f'<option value="{reg}" {"selected" if reg == "Dar es Salaam" else ""}>{reg}</option>'
        for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
    )
    default_districts = "".join(
        f'<option value="{d}">{d}</option>'
        for d in TZ_REGIONS_DISTRICTS.get("Dar es Salaam", [])
    )
    regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Kumbi &amp; Kalenda ya Nafasi — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:980px; margin:30px auto; padding:0 15px;">

            <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px; border-left:4px solid #8e44ad;">
                <h3 style="margin:0 0 6px; color:#2c3e50;">🔒 Funga Tarehe Zilizochukuliwa Nje ya Gophigo (Walk-in Sync)</h3>
                <p style="color:#7f8c8d; font-size:13px; margin-top:0;">Ukumbi, Hoteli au Apartment ikijaa kwa mteja wa mlangoni, ifunge hapa bure (hakuna kamisheni) ili Gophigo isiuze tarehe hiyo tena.</p>
                <form action="/author/availability/block" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:10px;">
                    <select name="product_id" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        {sync_options or '<option value="">Sajili Ukumbi au Hotel kwanza</option>'}
                    </select>
                    <div><label style="font-size:11px;">Kuanzia Tarehe:</label><input type="date" name="start_date" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                    <div><label style="font-size:11px;">Hadi Tarehe:</label><input type="date" name="end_date" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                    <div><label style="font-size:11px;">Idadi (1 kwa Ukumbi):</label><input type="number" name="units_blocked" value="1" min="1" required style="width:100%; padding:9px; border:1px solid #ccc; border-radius:6px;"></div>
                    <input type="text" name="note" placeholder="Maelezo (mfano: Harusi ya Juma)" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <button type="submit" style="background:#8e44ad; color:white; border:none; padding:10px; border-radius:6px; font-weight:bold; cursor:pointer;">🔒 Funga Tarehe Hii</button>
                </form>

                <div style="overflow-x:auto; margin-top:14px;">
                    <table style="width:100%; border-collapse:collapse; font-size:13px; text-align:left;">
                        <thead><tr style="background:#f8f9fa;"><th style="padding:8px;">Mali</th><th style="padding:8px;">Tarehe</th><th style="padding:8px;">Maelezo</th><th style="padding:8px;">Hatua</th></tr></thead>
                        <tbody>{block_rows or '<tr><td colspan="4" style="padding:12px; color:#7f8c8d; text-align:center;">Hakuna tarehe iliyofungwa kwa walk-in bado.</td></tr>'}</tbody>
                    </table>
                </div>
            </div>

            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <h2 style="margin:0 0 6px; color:#2c3e50;">🏛️ Sajili Ukumbi wa Harusi, Sherehe au Mikutano (Hall)</h2>
                <form action="/author/halls/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px; margin-top:14px;">
                    <input type="text" name="title" placeholder="Jina la Ukumbi (mfano: Gophigo Outdoor Wedding Hall)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="region" id="hallRegionSelect" onchange="updateHallDistricts()" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        {region_options}
                    </select>
                    <select name="district" id="hallDistrictSelect" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        {default_districts}
                    </select>
                    <input type="text" name="street_landmark" placeholder="Mtaa / Kata (mfano: Kigamboni / Mjimwema)" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="hall_capacity" placeholder="Uwezo wa Watu (mfano: 400)" min="10" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="price" placeholder="Bei kwa Siku TZS (mfano: 1500000)" min="10000" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="deposit_percent" style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="30">Kianzio (Deposit): 30%</option>
                        <option value="50">Kianzio (Deposit): 50%</option>
                        <option value="100">Malipo Kamili Tu (100%)</option>
                    </select>

                    <div style="grid-column: 1 / -1; background:#f8f9fa; padding:12px; border-radius:8px; border:1px solid #e1e8ed;">
                        <strong style="font-size:13px; color:#2c3e50; display:block; margin-bottom:8px;">💳 Lipa Namba / Akaunti ya Kupokea Malipo:</strong>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select name="payout_method" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                                <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                                <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas</option>
                                <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                                <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                                <option value="Simu - M-Pesa">Simu - M-Pesa</option>
                                <option value="Benki - CRDB">Benki - CRDB</option>
                                <option value="Benki - NMB">Benki - NMB</option>
                            </select>
                            <input type="text" name="payout_account" value="{saved_phone}" placeholder="Lipa Namba / Simu / Akaunti" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                            <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Mpokeaji" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#f3e8ff; padding:14px; border-radius:8px; border:1.5px dashed #8e44ad;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <label style="font-size:13px; font-weight:bold; color:#2c3e50;">📸 Picha za Ukumbi (Angalau 3 — Nje, Ndani, Mabwawa/Maegesho):</label>
                            <span id="hallCounterBadge" style="background:#e74c3c; color:white; padding:4px 10px; border-radius:12px; font-size:12px; font-weight:bold;">Picha: 0 (Zinahitajika 3+)</span>
                        </div>
                        <input type="file" id="hallHiddenPhotos" name="photos" accept="image/*" multiple style="display:none;">
                        <input type="file" id="hallPickerBtn" accept="image/*" multiple style="display:none;">
                        <button type="button" onclick="document.getElementById('hallPickerBtn').click()" style="background:#8e44ad; color:white; border:none; padding:9px 16px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:13px;">+ Chagua Picha (3+)</button>
                        <div id="hallPreviewGrid" style="display:flex; flex-wrap:wrap; gap:10px; margin-top:10px;"></div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#fff8e1; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px;">
                        <input type="checkbox" id="acceptHallTerms" name="accept_terms" value="yes" required style="margin-top:4px; width:18px; height:18px; cursor:pointer;">
                        <label for="acceptHallTerms" style="font-size:12.5px; color:#78350f; line-height:1.5; cursor:pointer;">
                            <strong>Mkataba &amp; Uwajibikaji (Terms &amp; Conditions):</strong> Ninakubali Vigezo na Masharti ya <strong>GOPHIGO</strong>. Ninathibitisha kuwa tarehe, bei, na picha za ukumbi nilizoweka ni sahihi, na nitawajibika kikamilifu kwa hasara au usumbufu wowote utakaosababishwa na upande wangu kwa mteja.
                        </label>
                    </div>

                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:12px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1; font-size:15px;">Hifadhi Ukumbi Wangu</button>
                </form>
            </div>

            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h3 style="margin-top:0;">Kumbi Zako</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:10px;">Ukumbi</th><th style="padding:10px;">Mahali</th><th style="padding:10px;">Bei</th><th style="padding:10px;">Hali &amp; Hariri</th></tr></thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center; color:#7f8c8d;">Bado hujasajili ukumbi.</td></tr>'}</tbody>
                </table>
            </div>
        </div>

        <script>
        const HALL_TZ_DATA = {regions_json};
        function updateHallDistricts() {{
            const reg = document.getElementById('hallRegionSelect').value;
            const distSel = document.getElementById('hallDistrictSelect');
            distSel.innerHTML = '';
            (HALL_TZ_DATA[reg] || []).forEach(function(d) {{
                const opt = document.createElement('option');
                opt.value = d;
                opt.textContent = d;
                distSel.appendChild(opt);
            }});
        }}

        (function() {{
            const picker = document.getElementById('hallPickerBtn');
            const hiddenInput = document.getElementById('hallHiddenPhotos');
            const grid = document.getElementById('hallPreviewGrid');
            const badge = document.getElementById('hallCounterBadge');
            let filesArr = [];
            function render() {{
                const dt = new DataTransfer();
                filesArr.forEach(f => dt.items.add(f));
                hiddenInput.files = dt.files;
                badge.style.background = filesArr.length >= 3 ? '#27ae60' : '#e74c3c';
                badge.textContent = filesArr.length >= 3 ? '✅ Picha: ' + filesArr.length + ' (Tayari!)' : 'Picha: ' + filesArr.length + ' (Zinahitajika 3+)';
                grid.innerHTML = '';
                filesArr.forEach((file, idx) => {{
                    const d = document.createElement('div');
                    d.style.cssText = 'position:relative; width:82px; height:82px; border-radius:8px; overflow:hidden; border:1px solid #ccc;';
                    d.innerHTML = '<img src="' + URL.createObjectURL(file) + '" style="width:100%; height:100%; object-fit:cover;"><button type="button" style="position:absolute; top:2px; right:2px; background:#e74c3c; color:white; border:none; width:19px; height:19px; border-radius:50%; cursor:pointer; font-size:11px;">✕</button>';
                    d.querySelector('button').onclick = () => {{ filesArr.splice(idx, 1); render(); }};
                    grid.appendChild(d);
                }});
            }}
            picker.addEventListener('change', () => {{
                Array.from(picker.files).forEach(f => {{ if (filesArr.length < 8) filesArr.push(f); }});
                picker.value = '';
                render();
            }});
        }})();
        </script>
        {FOOTER}
    </body>
    </html>
    """

@app.post("/author/availability/block-room")
def author_block_specific_room(
    request: Request,
    product_id: int = Form(...),
    room_id: str = Form(""),
    start_date: str = Form(...),
    end_date: str = Form(...),
    units_blocked: int = Form(1),
    note: str = Form("Nje ya Gophigo / Walk-in"),
    redirect_to: str = Form("/author/stays"),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    safe_redirect = redirect_to if (redirect_to or "").startswith("/") else "/author/stays"
    parsed_room_id = int(room_id) if str(room_id or "").isdigit() else None

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        prop = session.get(Product, product_id)
        if not author or not prop or prop.author_id != author.id:
            return HTMLResponse("<h3>Unauthorized</h3>", status_code=403)

        max_allowed = 50
        if parsed_room_id is not None:
            rm = session.get(HotelRoom, parsed_room_id)
            if rm and rm.product_id == prop.id:
                max_allowed = max(1, int(rm.total_rooms or 1))

        clean_units = max(1, min(max_allowed, int(units_blocked or 1)))
        clean_end = end_date if (end_date or "") >= (start_date or "") else start_date

        session.add(
            AvailabilityBlock(
                product_id=prop.id,
                room_id=parsed_room_id,
                start_date=start_date.strip(),
                end_date=clean_end.strip(),
                units_blocked=clean_units,
                source="outside_gophigo",
                note=(note or "Nje ya Gophigo").strip(),
            )
        )
        session.commit()

    return RedirectResponse(url=safe_redirect, status_code=303)
@app.post("/author/availability/unblock/{block_id}")
def author_unblock_availability(
    request: Request,
    block_id: int,
    redirect_to: str = Form("/author/halls"),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    safe_next = redirect_to if (redirect_to or "").startswith("/") else "/author/halls"
    with Session(engine) as session:
        blk = session.get(AvailabilityBlock, block_id)
        if blk:
            session.delete(blk)
            session.commit()
    return RedirectResponse(url=safe_next, status_code=303)

@app.post("/author/halls/add")
async def author_add_hall(
    request: Request,
    title: str = Form(...),
    region: str = Form(...),
    district: str = Form(""),
    street_landmark: str = Form(""),
    hall_capacity: int = Form(200),
    price: float = Form(...),
    deposit_percent: int = Form(30),
    payout_method: str = Form(...),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    accept_terms: str = Form(""),
    photos: list[UploadFile] = File(...),
):
    if accept_terms != "yes":
        return HTMLResponse(
            "<script>alert('❌ Lazima ukubali Vigezo na Masharti (Terms & Conditions) kabla ya kusajili ukumbi!'); window.history.back();</script>",
            status_code=400,
        )

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/halls", status_code=303)

    valid_photos = [p for p in photos if p.filename]
    if len(valid_photos) < 3:
        return HTMLResponse("<script>alert('Pakia picha zisizopungua 3 za ukumbi!'); window.history.back();</script>", status_code=400)

    uploaded_urls = []
    for photo in valid_photos[:8]:
        up = cloudinary.uploader.upload(photo.file, folder="gophigo_halls", resource_type="image")
        if up.get("secure_url"):
            uploaded_urls.append(up["secure_url"])

    full_district = f"{district.strip()} ({street_landmark.strip()})".strip(" ()") if street_landmark.strip() else district.strip()

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        dup = session.exec(
            select(Product).where(
                Product.author_id == author.id,
                Product.category == "Hall",
                Product.title == title.strip(),
            )
        ).first()
        if dup:
            return RedirectResponse(url="/author/halls", status_code=303)

        hall = Product(
            author_id=author.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category="Hall",
            price=price,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region.strip(),
            region_code=region.strip()[:3].upper(),
            district=full_district,
            payout_method=payout_method.strip(),
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip().title(),
            product_code=f"HALL-{uuid.uuid4().hex[:6].upper()}",
            status="Draft",
        )
        session.add(hall)
        session.commit()
        session.refresh(hall)
        session.execute(
            text("UPDATE product SET hall_capacity = :cap, deposit_percent = :dep WHERE id = :pid"),
            {"cap": hall_capacity, "dep": deposit_percent, "pid": hall.id},
        )
        session.commit()

    return RedirectResponse(url="/author/halls", status_code=303)


@app.post("/author/halls/delete/{product_id}")
def author_delete_hall(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        hall = session.get(Product, product_id)
        if author and hall and hall.author_id == author.id and hall.category == "Hall":
            session.delete(hall)
            session.commit()
    return RedirectResponse(url="/author/halls", status_code=303)


@app.get("/author/halls/edit/{product_id}", response_class=HTMLResponse)
def author_edit_hall_page(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        hall = session.get(Product, product_id)
        if not author or not hall or hall.author_id != author.id or hall.category != "Hall":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        meta = session.execute(text("SELECT hall_capacity, deposit_percent FROM product WHERE id = :pid"), {"pid": hall.id}).first()
        cap = int((meta[0] if meta else 200) or 200)
        dep = int((meta[1] if meta else 30) or 30)

        region_opts = "".join(
            f'<option value="{reg}" {"selected" if hall.region == reg else ""}>{reg}</option>'
            for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
        )
        cur_districts = TZ_REGIONS_DISTRICTS.get(hall.region or "Dar es Salaam", [])
        dist_opts = "".join(
            f'<option value="{d}" {"selected" if (hall.district or "").startswith(d) else ""}>{d}</option>'
            for d in cur_districts
        )
        regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Edit {hall.title} — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:860px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
                    <h2 style="margin:0;">✏️ Hariri Ukumbi: {hall.title}</h2>
                    <a href="/author/halls" style="color:#2980b9; font-weight:bold; text-decoration:none; font-size:13px;">← Rudi Nyuma</a>
                </div>
                <form action="/author/halls/edit/{hall.id}" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px;">
                    <div><label style="font-size:12px; font-weight:bold;">Jina la Ukumbi:</label><input type="text" name="title" value="{hall.title}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Mkoa:</label><select name="region" id="editHallRegSel" onchange="loadEditHallDists()" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px;">{region_opts}</select></div>
                    <div><label style="font-size:12px; font-weight:bold;">Wilaya:</label><select name="district" id="editHallDistSel" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px;">{dist_opts}</select></div>
                    <div><label style="font-size:12px; font-weight:bold;">Uwezo wa Watu:</label><input type="number" name="hall_capacity" value="{cap}" min="10" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Bei kwa Siku (TZS):</label><input type="number" name="price" value="{int(hall.price)}" min="10000" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Kianzio (%):</label><input type="number" name="deposit_percent" value="{dep}" min="10" max="100" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Njia ya Malipo:</label><input type="text" name="payout_method" value="{hall.payout_method or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Lipa Namba / Akaunti:</label><input type="text" name="payout_account" value="{hall.payout_account or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Jina la Mpokeaji:</label><input type="text" name="payout_account_name" value="{hall.payout_account_name or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Ongeza Picha Mpya (Hiari):</label><input type="file" name="new_photos" accept="image/*" multiple style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <button type="submit" style="grid-column:1 / -1; background:#27ae60; color:white; border:none; padding:12px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:15px;">💾 Hifadhi Mabadiliko ya Ukumbi</button>
                </form>
            </div>
        </div>
        <script>
        const EDIT_HALL_TZ = {regions_json};
        function loadEditHallDists() {{
            const reg = document.getElementById('editHallRegSel').value;
            const dSel = document.getElementById('editHallDistSel');
            dSel.innerHTML = '';
            (EDIT_HALL_TZ[reg] || []).forEach(d => {{
                const o = document.createElement('option');
                o.value = d; o.textContent = d;
                dSel.appendChild(o);
            }});
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/author/halls/edit/{product_id}")
async def author_save_edited_hall(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    form = await request.form()
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        hall = session.get(Product, product_id)
        if author and hall and hall.author_id == author.id and hall.category == "Hall":
            hall.title = str(form.get("title") or hall.title).strip()
            hall.region = str(form.get("region") or hall.region).strip()
            hall.district = str(form.get("district") or hall.district).strip()
            hall.price = float(form.get("price") or hall.price)
            hall.payout_method = str(form.get("payout_method") or hall.payout_method).strip()
            hall.payout_account = str(form.get("payout_account") or hall.payout_account).strip()
            hall.payout_account_name = str(form.get("payout_account_name") or hall.payout_account_name).strip()

            new_photos = [p for p in form.getlist("new_photos") if getattr(p, "filename", None)]
            if new_photos:
                cur_pics = json.loads(hall.gallery_images or "[]")
                for np in new_photos[:5]:
                    up = cloudinary.uploader.upload(np.file, folder="gophigo_halls", resource_type="image")
                    if up.get("secure_url"):
                        cur_pics.append(up["secure_url"])
                hall.gallery_images = json.dumps(cur_pics)
                if cur_pics:
                    hall.cover_image = cur_pics[0]

            session.add(hall)
            session.execute(
                text("UPDATE product SET hall_capacity = :cap, deposit_percent = :dep WHERE id = :pid"),
                {
                    "cap": int(form.get("hall_capacity") or 200),
                    "dep": int(form.get("deposit_percent") or 30),
                    "pid": hall.id,
                },
            )
            session.commit()

    return RedirectResponse(url="/author/halls", status_code=303)
    
    # --- CUSTOMER: VIEW & BOOK HALL (WITH LIVE AVAILABILITY CHECK) ---

@app.get("/hall/{product_id}", response_class=HTMLResponse)
def view_hall_page(request: Request, product_id: int, check_date: str = ""):
    with Session(engine) as session:
        hall = session.get(Product, product_id)
        if not hall or hall.category != "Hall":
            return HTMLResponse(f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Ukumbi haupatikani.</h2>{FOOTER}", status_code=404)

        meta = session.execute(text("SELECT hall_capacity, deposit_percent FROM product WHERE id = :pid"), {"pid": hall.id}).first()
        cap = int((meta[0] if meta else 200) or 200)
        dep_pct = int((meta[1] if meta else 30) or 30)

        pics = json.loads(hall.gallery_images or "[]") or ([hall.cover_image] if hall.cover_image else [])
        gallery_html = "".join([f'<img src="{u}" style="width:100%; height:200px; object-fit:cover; border-radius:10px;">' for u in pics])

        avail_banner = ""
        is_blocked = False
        if check_date:
            booked = get_unavailable_units_for_range(session, hall.id, check_date, check_date)
            if booked >= 1:
                is_blocked = True
                avail_banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px; border-radius:8px; font-weight:bold; margin-bottom:14px;">🔴 Samahani, tarehe {check_date} ukumbi huu UMESHACHUKULIWA (Gophigo au Walk-in). Chagua tarehe nyingine.</div>'
            else:
                avail_banner = f'<div style="background:#dcfce7; color:#166534; padding:12px; border-radius:8px; font-weight:bold; margin-bottom:14px;">🟢 Hongera! Tarehe {check_date} ukumbi uko WAZI. Lipia sasa kuufunga!</div>'

        dep_amt = round(float(hall.price) * (dep_pct / 100.0), 0)

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{hall.title} — Weka Nafasi ya Ukumbi</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:900px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <span style="background:#8e44ad; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">🏛️ EVENT HALL • UWEZO WA WATU {cap}</span>
                <h1 style="margin:10px 0 4px;">{hall.title}</h1>
                <p style="color:#7f8c8d; margin:0 0 14px;">📍 {hall.district or ''}, {hall.region or ''} • <strong>TZS {hall.price:,.0f} / siku</strong></p>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px;">{gallery_html}</div>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">1. Kagua Upatikanaji wa Tarehe</h3>
                <form method="GET" action="/hall/{hall.id}" style="display:flex; gap:10px; flex-wrap:wrap; margin-bottom:16px;">
                    <input type="date" name="check_date" value="{check_date}" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                    <button type="submit" style="background:#2c3e50; color:white; border:none; padding:10px 16px; border-radius:8px; font-weight:bold; cursor:pointer;">🔍 Angalia Kama Uko Wazi</button>
                </form>

                {avail_banner}

                <h3>2. Kamilisha Malipo Kufunga Tarehe</h3>
                <form action="/hall/{hall.id}/book" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px;">
                    <div><label style="font-size:12px;">Tarehe ya Tukio:</label><input type="date" name="event_date" value="{check_date}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                    <div>
                        <label style="font-size:12px;">Chaguo la Malipo:</label>
                        <select name="payment_plan" style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;">
                            <option value="full">Lipa Yote (100% — TZS {hall.price:,.0f})</option>
                            <option value="deposit">Lipa Kianzio ({dep_pct}% — TZS {dep_amt:,.0f})</option>
                        </select>
                    </div>
                    <div><label style="font-size:12px;">Jina Lako:</label><input type="text" name="customer_name" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                    <div><label style="font-size:12px;">Namba ya Simu (07...):</label><input type="tel" name="phone_number" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                    <button type="submit" {"disabled" if is_blocked else ""} style="grid-column: 1 / -1; background:{'#95a5a6' if is_blocked else '#27ae60'}; color:white; border:none; padding:13px; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer;">
                        {"🚫 Tarehe Hii Imejaa" if is_blocked else "📲 Lipia & Funga Ukumbi Sasa"}
                    </button>
                </form>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/hall/{product_id}/book")
async def submit_hall_booking(request: Request, product_id: int):
    form = await request.form()
    event_date = str(form.get("event_date") or "").strip()
    payment_plan = str(form.get("payment_plan") or "full").strip()
    customer_name = str(form.get("customer_name") or "Mteja").strip()
    phone_number = str(form.get("phone_number") or "").strip()

    if not event_date:
        return HTMLResponse(
            "<script>alert('Tafadhali chagua tarehe ya tukio!'); window.history.back();</script>",
            status_code=400,
        )

    with Session(engine) as session:
        hall = session.get(Product, product_id)
        if not hall:
            return RedirectResponse("/", status_code=303)

        if _get_booked_units_for_date(session, hall.id, event_date) >= 1:
            return HTMLResponse(
                f"<script>alert('Samahani, tarehe {event_date} ukumbi umeshachukuliwa! Chagua tarehe nyingine.'); window.history.back();</script>",
                status_code=400,
            )

        cust_email = get_signed_cookie(request, "customer_email")
        cust = session.exec(select(Customer).where(Customer.email == cust_email)).first() if cust_email else None
        if not cust:
            cust = session.exec(select(Customer)).first()
        if not cust:
            cust = Customer(
                fullname=customer_name,
                email=f"guest_{uuid.uuid4().hex[:6]}@gophigo.co.tz",
                password="guest_checkout_only",
            )
            session.add(cust)
            session.commit()
            session.refresh(cust)

        meta = session.execute(text("SELECT deposit_percent FROM product WHERE id = :pid"), {"pid": hall.id}).first()
        dep_pct = int((meta[0] if meta else 30) or 30)
        full_price = float(hall.price or 0)
        initial_chunk = full_price if payment_plan == "full" else round(full_price * (dep_pct / 100.0), 0)
        fee = round(full_price * 0.10, 2)
        share = round(full_price - fee, 2)
        ref = f"HALL-{uuid.uuid4().hex[:6].upper()}"

        p = Purchase(
            customer_id=cust.id,
            author_id=hall.author_id,
            book_title=f"{hall.title} (Tarehe: {event_date})",
            format_bought="Hall",
            phone_number=phone_number,
            region=hall.region,
            reference=ref,
            status="pending",
            amount_paid=0.0,
            total_price=full_price,
            balance_due=full_price,
            check_in_date=event_date,
            check_out_date=event_date,
            nights=1,
            rooms_booked=1,
            gophigo_fee=fee,
            partner_share=share,
        )
        session.add(p)
        session.commit()
        session.refresh(p)

        session.execute(
            text("UPDATE purchase SET product_id = :pid, event_date = :dt, payment_plan = :pp WHERE id = :id"),
            {"pid": hall.id, "dt": event_date, "pp": payment_plan, "id": p.id},
        )
        session.commit()

    return RedirectResponse(url=f"/stays/pay/{ref}", status_code=303)

# --- PARTNER & CUSTOMER: FUN, SWIMMING POOLS & KIDS PARKS (FUNCITY) ---

@app.get("/author/fun", response_class=HTMLResponse)
def author_manage_fun_parks(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/fun", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/fun", status_code=303)

        parks = session.exec(
            select(Product).where(Product.author_id == author.id, Product.category == "Fun")
        ).all()

        park_opts = "".join([f'<option value="{p.id}">{p.title} ({p.district or p.region})</option>' for p in parks])
        rows = ""
        for p in parks:
            tiers = session.exec(select(FunTicketTier).where(FunTicketTier.product_id == p.id)).all()
            tier_txt = ", ".join([f"{t.tier_name} (TZS {t.price:,.0f})" for t in tiers]) or "-"
            pics = json.loads(p.gallery_images or "[]")
            st_color = "#27ae60" if p.status == "Approved" else "#e67e22"
            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;"><strong>{p.title}</strong><div style="font-size:11px; color:#7f8c8d;">📸 Picha {len(pics)}</div></td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{p.region} ({p.district or '-'})</td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-size:12.5px;">{tier_txt}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;"><span style="color:{st_color}; font-weight:bold;">{p.status}</span></td>
            </tr>
            """

        saved_phone = author.payout_account or author.phone_number or ""
        saved_name = author.payout_account_name or author.fullname or ""

    tier_box = ""
    if parks:
        tier_box = f"""
        <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px; border-left:4px solid #00a8ff;">
            <h3 style="margin:0 0 8px;">🎟️ Ongeza Kifurushi cha Tiketi (Mtoto / Mtu Mzima / VIP)</h3>
            <form action="/author/fun/add-tier" method="POST" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:10px;">
                <select name="product_id" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">{park_opts}</select>
                <input type="text" name="tier_name" placeholder="Mfano: Kuogelea Mtu Mzima / Kids All-Access" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                <input type="number" name="price" placeholder="Bei TZS (mfano: 10000)" min="500" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                <button type="submit" style="background:#00a8ff; color:white; border:none; padding:10px; border-radius:6px; font-weight:bold; cursor:pointer;">+ Ongeza Tiketi</button>
            </form>
        </div>
        """

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Burudani, Kuogelea &amp; Michezo — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:980px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <h2 style="margin:0 0 6px; color:#2c3e50;">🎡 Sajili Eneo la Burudani, Kuogelea au Michezo ya Watoto (Fun &amp; Pools)</h2>
                <form action="/author/fun/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px; margin-top:14px;">
                    <input type="text" name="title" placeholder="Jina (mfano: Gophigo Swimming Pools & Kids Park)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <select name="region_code" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        <option value="DAR">Dar es Salaam / Kigamboni</option>
                        <option value="MWZ">Mwanza</option>
                        <option value="ARU">Arusha</option>
                        <option value="ZNZ">Zanzibar</option>
                        <option value="KIG">Kigoma</option>
                    </select>
                    <input type="text" name="district" placeholder="Wilaya / Eneo" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="text" name="first_tier" placeholder="Tiketi ya Kwanza (mfano: Kiingilio Mtoto)" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                    <input type="number" name="price" placeholder="Bei ya Kiingilio TZS (mfano: 5000)" min="500" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">

                    <div style="grid-column: 1 / -1; background:#f8f9fa; padding:12px; border-radius:8px; border:1px solid #e1e8ed;">
                        <strong style="font-size:13px; display:block; margin-bottom:8px;">💳 Lipa Namba / Akaunti ya Kupokea Malipo:</strong>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select name="payout_method" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                                <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                                <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas</option>
                                <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                                <option value="Simu - M-Pesa">Simu - M-Pesa</option>
                                <option value="Benki - CRDB">Benki - CRDB</option>
                                <option value="Benki - NMB">Benki - NMB</option>
                            </select>
                            <input type="text" name="payout_account" value="{saved_phone}" placeholder="Lipa Namba / Simu / Akaunti" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                            <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Mpokeaji" required style="padding:10px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>

                    <div style="grid-column: 1 / -1; background:#e0f7fa; padding:14px; border-radius:8px; border:1.5px dashed #00a8ff;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <label style="font-size:13px; font-weight:bold;">📸 Picha za Mabwawa / Michezo (Angalau 3):</label>
                            <span id="funCounterBadge" style="background:#e74c3c; color:white; padding:4px 10px; border-radius:12px; font-size:12px; font-weight:bold;">Picha: 0 (Zinahitajika 3+)</span>
                        </div>
                        <input type="file" id="funHiddenPhotos" name="photos" accept="image/*" multiple style="display:none;">
                        <input type="file" id="funPickerBtn" accept="image/*" multiple style="display:none;">
                        <button type="button" onclick="document.getElementById('funPickerBtn').click()" style="background:#00a8ff; color:white; border:none; padding:9px 16px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:13px;">+ Chagua Picha (3+)</button>
                        <div id="funPreviewGrid" style="display:flex; flex-wrap:wrap; gap:10px; margin-top:10px;"></div>
                    </div>

                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:12px; border-radius:6px; font-weight:bold; cursor:pointer; grid-column: 1 / -1; font-size:15px;">Hifadhi Eneo la Burudani</button>
                </form>
            </div>

            {tier_box}

            <div style="background:white; padding:20px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h3 style="margin-top:0;">Maeneo Yako ya Burudani</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:10px;">Eneo</th><th style="padding:10px;">Mahali</th><th style="padding:10px;">Tiketi</th><th style="padding:10px;">Hali</th></tr></thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center; color:#7f8c8d;">Bado hujasajili eneo la burudani.</td></tr>'}</tbody>
                </table>
            </div>
        </div>

        <script>
        (function() {{
            const picker = document.getElementById('funPickerBtn');
            const hiddenInput = document.getElementById('funHiddenPhotos');
            const grid = document.getElementById('funPreviewGrid');
            const badge = document.getElementById('funCounterBadge');
            let filesArr = [];
            function render() {{
                const dt = new DataTransfer();
                filesArr.forEach(f => dt.items.add(f));
                hiddenInput.files = dt.files;
                badge.style.background = filesArr.length >= 3 ? '#27ae60' : '#e74c3c';
                badge.textContent = filesArr.length >= 3 ? '✅ Picha: ' + filesArr.length + ' (Tayari!)' : 'Picha: ' + filesArr.length + ' (Zinahitajika 3+)';
                grid.innerHTML = '';
                filesArr.forEach((file, idx) => {{
                    const d = document.createElement('div');
                    d.style.cssText = 'position:relative; width:82px; height:82px; border-radius:8px; overflow:hidden; border:1px solid #ccc;';
                    d.innerHTML = '<img src="' + URL.createObjectURL(file) + '" style="width:100%; height:100%; object-fit:cover;"><button type="button" style="position:absolute; top:2px; right:2px; background:#e74c3c; color:white; border:none; width:19px; height:19px; border-radius:50%; cursor:pointer; font-size:11px;">✕</button>';
                    d.querySelector('button').onclick = () => {{ filesArr.splice(idx, 1); render(); }};
                    grid.appendChild(d);
                }});
            }}
            picker.addEventListener('change', () => {{
                Array.from(picker.files).forEach(f => {{ if (filesArr.length < 8) filesArr.push(f); }});
                picker.value = '';
                render();
            }});
        }})();
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/author/fun/add")
async def author_add_fun_park(
    request: Request,
    title: str = Form(...),
    region_code: str = Form(...),
    district: str = Form(""),
    first_tier: str = Form(...),
    price: float = Form(...),
    payout_method: str = Form(...),
    payout_account: str = Form(...),
    payout_account_name: str = Form(...),
    photos: list[UploadFile] = File(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    valid_photos = [p for p in photos if p.filename]
    if len(valid_photos) < 3:
        return HTMLResponse("<script>alert('Pakia picha zisizopungua 3!'); window.history.back();</script>", status_code=400)

    uploaded_urls = []
    for photo in valid_photos[:8]:
        up = cloudinary.uploader.upload(photo.file, folder="gophigo_fun", resource_type="image")
        if up.get("secure_url"):
            uploaded_urls.append(up["secure_url"])

    region_names = {"DAR": "Dar es Salaam", "MWZ": "Mwanza", "ARU": "Arusha", "ZNZ": "Zanzibar", "KIG": "Kigoma"}

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login", status_code=303)

        park = Product(
            author_id=author.id,
            title=title.strip(),
            ussd_short_name=title.strip()[:14],
            category="Fun",
            price=price,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region_names.get(region_code, region_code),
            region_code=region_code,
            district=district.strip().title(),
            payout_method=payout_method.strip(),
            payout_account=payout_account.strip(),
            payout_account_name=payout_account_name.strip().title(),
            product_code=f"FUN-{uuid.uuid4().hex[:6].upper()}",
            status="Draft",
        )
        session.add(park)
        session.commit()
        session.refresh(park)
        session.add(FunTicketTier(product_id=park.id, tier_name=first_tier.strip(), price=float(price)))
        session.commit()

    return RedirectResponse(url="/author/fun", status_code=303)


@app.post("/author/fun/add-tier")
def author_add_fun_tier(request: Request, product_id: int = Form(...), tier_name: str = Form(...), price: float = Form(...)):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        park = session.get(Product, product_id)
        if author and park and park.author_id == author.id:
            session.add(FunTicketTier(product_id=park.id, tier_name=tier_name.strip(), price=float(price)))
            session.commit()
    return RedirectResponse(url="/author/fun", status_code=303)


@app.get("/fun/{product_id}", response_class=HTMLResponse)
def view_fun_park_page(request: Request, product_id: int):
    with Session(engine) as session:
        park = session.get(Product, product_id)
        if not park or park.category != "Fun":
            return HTMLResponse(f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Eneo halikupatikana.</h2>{FOOTER}", status_code=404)

        pics = json.loads(park.gallery_images or "[]") or ([park.cover_image] if park.cover_image else [])
        gallery_html = "".join([f'<img src="{u}" style="width:100%; height:195px; object-fit:cover; border-radius:10px;">' for u in pics])

        tiers = session.exec(select(FunTicketTier).where(FunTicketTier.product_id == park.id, FunTicketTier.is_active == True)).all()
        tier_rows = ""
        for t in tiers:
            tier_rows += f"""
            <div style="display:flex; justify-content:space-between; align-items:center; padding:12px; border-bottom:1px solid #eee;">
                <div><strong>{t.tier_name}</strong><div style="color:#27ae60; font-weight:bold;">TZS {t.price:,.0f} / tiketi</div></div>
                <input type="number" name="tier_{t.id}" value="0" min="0" max="50" style="width:65px; padding:8px; border:1px solid #ccc; border-radius:6px; text-align:center; font-weight:bold;">
            </div>
            """

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{park.title} — Tiketi za Burudani &amp; Kuogelea</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:900px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <span style="background:#00a8ff; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">🎡 FUN, POOLS &amp; KIDS PARK</span>
                <h1 style="margin:10px 0 4px;">{park.title}</h1>
                <p style="color:#7f8c8d; margin:0 0 14px;">📍 {park.district or ''}, {park.region or ''}</p>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px;">{gallery_html}</div>
            </div>

            <form action="/fun/{park.id}/buy" method="POST" style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">Chagua Idadi ya Tiketi</h3>
                <div style="border:1px solid #eee; border-radius:8px; margin-bottom:16px;">{tier_rows}</div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-bottom:14px;">
                    <input type="date" name="visit_date" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                    <input type="text" name="customer_name" placeholder="Jina Lako" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                    <input type="tel" name="phone_number" placeholder="Namba ya Simu (07...)" required style="padding:10px; border:1px solid #ccc; border-radius:8px;">
                </div>
                <button type="submit" style="width:100%; background:#27ae60; color:white; border:none; padding:13px; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer;">🎟️ Lipia &amp; Pata Tiketi Yako ya Getini</button>
            </form>
        </div>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/fun/{product_id}/buy")
async def submit_fun_tickets(request: Request, product_id: int):
    form = await request.form()
    visit_date = str(form.get("visit_date") or "")
    customer_name = str(form.get("customer_name") or "Mteja").strip()
    phone_number = str(form.get("phone_number") or "").strip()

    with Session(engine) as session:
        park = session.get(Product, product_id)
        if not park:
            return RedirectResponse("/", status_code=303)

        tiers = session.exec(select(FunTicketTier).where(FunTicketTier.product_id == park.id)).all()
        total = 0.0
        lines = []
        for t in tiers:
            raw = form.get(f"tier_{t.id}")
            qty = int(raw) if (raw and str(raw).isdigit()) else 0
            
            if qty > 0:
                total += qty * float(t.price)
                lines.append(f"{t.tier_name} x{qty}")

        if total <= 0:
            return HTMLResponse("<script>alert('Chagua angalau tiketi moja!'); window.history.back();</script>", status_code=400)

        fee = round(total * 0.10, 2)
        share = round(total - fee, 2)
        ref = f"FUN-{uuid.uuid4().hex[:6].upper()}"
        gate_pin = f"GP-{random.randint(10000, 99999)}"

        p = Purchase(
            author_id=park.author_id,
            book_title=f"{park.title}: {', '.join(lines)}",
            format_bought="Fun",
            amount_paid=total,
            gophigo_fee=fee,
            partner_share=share,
            reference=ref,
            status="pending",
            region=park.region,
        )
        session.add(p)
        session.commit()
        session.refresh(p)
        session.execute(
            text("UPDATE purchase SET product_id = :pid, event_date = :dt, ticket_code = :tc WHERE id = :id"),
            {"pid": park.id, "dt": visit_date, "tc": gate_pin, "id": p.id},
        )
        session.commit()

        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        norm_phone = _normalize_tz_phone(phone_number)
        if snippe_key and norm_phone:
            import httpx
            try:
                httpx.post(
                    "https://api.snippe.sh/v1/payments",
                    json={
                        "payment_type": "mobile",
                        "details": {"amount": int(total), "currency": "TZS"},
                        "phone_number": norm_phone,
                        "customer": {"firstname": customer_name.split()[0], "lastname": customer_name.split()[-1], "email": "fun@gophigo.co.tz"},
                        "metadata": {"purchase_reference": ref},
                    },
                    headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                    timeout=15.0,
                )
            except Exception as e:
                print("Snippe Fun error:", e)

    return HTMLResponse(
        f"{get_navbar(request)}<div style='max-width:540px; margin:40px auto; background:white; padding:26px; border-radius:14px; text-align:center; box-shadow:0 3px 12px rgba(0,0,0,0.08);'>"
        f"<h2 style='color:#00a8ff;'>🎟️ Tiketi Yako ya Getini Tayari!</h2>"
        f"<div style='background:#f0f7ff; border:2px dashed #1677ff; padding:14px; border-radius:10px; margin:14px 0;'>"
        f"<div style='font-size:12px; color:#0050b3;'>NAMBA YA TIKETI (ONYESHA GETINI):</div>"
        f"<div style='font-size:28px; font-weight:900; letter-spacing:3px; color:#003a8c;'>{gate_pin}</div></div>"
        f"<p><strong>{park.title}</strong> ({visit_date}) • Jumla: <strong>TZS {total:,.0f}</strong></p>"
        f"<a href='/' style='display:inline-block; margin-top:10px; background:#2c3e50; color:white; padding:10px 20px; border-radius:8px; text-decoration:none;'>Rudi Sokoni</a></div>{FOOTER}"
    )


# --- ADMIN: APPROVE HALLS & FUN PARKS ---

@app.get("/admin/venues", response_class=HTMLResponse)
def admin_manage_venues(request: Request):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    with Session(engine) as session:
        venues = session.exec(
            select(Product).where(Product.category.in_(["Hall", "Fun", "Bus"])).order_by(Product.id.desc())
        ).all()

        rows = ""
        for v in venues:
            pics = json.loads(v.gallery_images or "[]") or ([v.cover_image] if v.cover_image else [])
            thumbs_html = "".join(
                f'<a href="{u}" target="_blank"><img src="{u}" style="width:52px; height:42px; object-fit:cover; border-radius:5px; border:1px solid #cbd5e1;"></a>'
                for u in pics[:4]
            )
            st_color = "#27ae60" if v.status == "Approved" else ("#e74c3c" if v.status == "Rejected" else "#e67e22")
            badge_bg = "#8e44ad" if v.category == "Hall" else ("#e74c3c" if v.category == "Bus" else "#00a8ff")

            extra_spec = ""
            if v.category == "Hall":
                meta = session.execute(text("SELECT hall_capacity, deposit_percent FROM product WHERE id = :pid"), {"pid": v.id}).first()
                cap = int((meta[0] if meta else 0) or 0)
                dep = int((meta[1] if meta else 30) or 30)
                extra_spec = f"👥 Uwezo: <strong>{cap} watu</strong> • Kianzio: <strong>{dep}%</strong>"
            elif v.category == "Fun":
                tiers = session.exec(select(FunTicketTier).where(FunTicketTier.product_id == v.id)).all()
                extra_spec = "🎟️ " + (", ".join(f"{t.tier_name} ({t.price:,.0f})" for t in tiers) or "Hakuna tiketi")
            elif v.category == "Bus":
                meta = session.execute(text("SELECT route_from, route_to, departure_time, total_seats FROM product WHERE id = :pid"), {"pid": v.id}).first()
                if meta:
                    extra_spec = f"🛣️ {meta[0]} ➔ {meta[1]} • ⏰ {meta[2]} • 💺 Viti {meta[3]}"

            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <span style="background:{badge_bg}; color:white; padding:2px 8px; border-radius:4px; font-size:11px;">{v.category}</span>
                    <strong style="margin-left:6px; font-size:14.5px;">{v.title}</strong>
                    <div style="font-size:12px; color:#334155; margin-top:4px;">{extra_spec}</div>
                    <div style="font-size:11.5px; color:#64748b; margin-top:3px;">💳 {v.payout_method or '-'}: <strong>{v.payout_account or '-'}</strong> ({v.payout_account_name or '-'})</div>
                    <div style="display:flex; gap:5px; flex-wrap:wrap; margin-top:6px;">{thumbs_html}</div>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee;">{v.region or '-'}<br><small style="color:#64748b;">{v.district or '-'}</small></td>
                <td style="padding:10px; border-bottom:1px solid #eee; font-weight:bold;">TZS {v.price:,.0f}</td>
                <td style="padding:10px; border-bottom:1px solid #eee;">
                    <div style="color:{st_color}; font-weight:bold; margin-bottom:6px;">{v.status}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <form action="/admin/venues/approve/{v.id}" method="POST" style="margin:0;">
                            <button type="submit" style="background:#27ae60; color:white; border:none; padding:6px 12px; border-radius:5px; font-weight:bold; cursor:pointer; font-size:12px;">✅ Approve</button>
                        </form>
                        <form action="/admin/venues/reject/{v.id}" method="POST" style="margin:0;">
                            <button type="submit" style="background:#e74c3c; color:white; border:none; padding:6px 12px; border-radius:5px; font-weight:bold; cursor:pointer; font-size:12px;">❌ Reject</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Admin — Kumbi, Burudani &amp; Mabasi</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0;">
        {get_navbar(request)}
        <div style="max-width:1040px; margin:30px auto; padding:0 15px;">
            <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); overflow-x:auto;">
                <h2 style="margin-top:0;">🏛️🎡🚌 Simamia Kumbi (Halls), Burudani (Fun) &amp; Mabasi</h2>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:14px;">
                    <thead>
                        <tr style="background:#f8f9fa;">
                            <th style="padding:10px;">Huduma, Picha &amp; Maelezo</th>
                            <th style="padding:10px;">Mahali</th>
                            <th style="padding:10px;">Bei</th>
                            <th style="padding:10px;">Hatua (Approve / Reject)</th>
                        </tr>
                    </thead>
                    <tbody>{rows or '<tr><td colspan="4" style="padding:20px; text-align:center;">Hakuna huduma inayosubiri uhakiki.</td></tr>'}</tbody>
                </table>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """

@app.post("/admin/venues/approve/{product_id}")
def admin_approve_venue(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        v = session.get(Product, product_id)
        if v:
            v.status = "Approved"
            session.add(v)
            session.commit()
    return RedirectResponse(url="/admin/venues", status_code=303)


@app.post("/admin/venues/reject/{product_id}")
def admin_reject_venue(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        v = session.get(Product, product_id)
        if v:
            v.status = "Rejected"
            session.add(v)
            session.commit()
    return RedirectResponse(url="/admin/venues", status_code=303)


@app.get("/stays/{product_id}", response_class=HTMLResponse)
def view_stay_rooms(
    request: Request,
    product_id: int,
    check_in: str = "",
    check_out: str = "",
):
    with Session(engine) as session:
        stay = session.get(Product, product_id)
        if not stay or stay.category not in ("Hotel", "Apartment"):
            return HTMLResponse(
                f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Hoteli au Apartment haikupatikana.</h2>{FOOTER}",
                status_code=404,
            )

        pics = json.loads(stay.gallery_images or "[]") or ([stay.cover_image] if stay.cover_image else [])
        gallery_html = "".join(
            [f'<img src="{u}" style="width:100%; height:200px; object-fit:cover; border-radius:10px;">' for u in pics]
        )

        rooms = session.exec(
            select(HotelRoom).where(HotelRoom.product_id == stay.id, HotelRoom.is_active == True)
        ).all()

        room_cards = ""
        for r in rooms:
            booked_cnt = get_unavailable_units_for_range(session, stay.id, check_in, check_out, room_id=r.id) if check_in else 0
            rem = max(0, int(r.total_rooms or 1) - booked_cnt)
            avail_badge = (
                f'<span style="color:#e74c3c; font-weight:bold;">🔴 Vyumba Vimejaa ({check_in})</span>'
                if (check_in and rem == 0)
                else f'<span style="color:#27ae60; font-weight:bold;">🟢 Vyumba Vilivyobaki Wazi: {rem} / {r.total_rooms}</span>'
            )
            room_cards += f"""
            <div style="border:1px solid #e1e8ed; border-radius:10px; padding:14px; margin-bottom:12px; background:#fafbfc;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                    <div>
                        <strong style="font-size:16px; color:#2c3e50;">🛏️ {r.room_type}</strong>
                        <div style="font-size:12.5px; color:#7f8c8d;">{r.amenities or 'Wi-Fi, AC, Bafuni Ndani'}</div>
                        <div style="font-size:12.5px; margin-top:4px;">{avail_badge}</div>
                    </div>
                    <div style="text-align:right;">
                        <div style="font-size:17px; font-weight:800; color:#27ae60;">TZS {r.rate_per_night:,.0f} <span style="font-size:11px; font-weight:normal;">/ usiku</span></div>
                        <label style="font-size:12px; display:inline-block; margin-top:6px;">
                            Idadi ya Vyumba:
                            <input type="number" name="room_{r.id}" value="0" min="0" max="{rem}" {"disabled" if rem == 0 else ""}
                                   style="width:58px; padding:6px; border:1px solid #ccc; border-radius:6px; text-align:center; font-weight:bold;">
                        </label>
                    </div>
                </div>
            </div>
            """

        if not room_cards:
            room_cards = '<p style="color:#7f8c8d; padding:14px; background:#f8f9fa; border-radius:8px;">Mmiliki bado hajaongeza aina za vyumba kwenye mali hii.</p>'

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{stay.title} — Vyumba &amp; Malazi</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:920px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <span style="background:#2ecc71; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">🏨 {stay.category.upper()}</span>
                <h1 style="margin:10px 0 4px;">{stay.title}</h1>
                <p style="color:#7f8c8d; margin:0 0 14px;">📍 {stay.district or ''}, {stay.region or ''}</p>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px;">{gallery_html}</div>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">1. Kagua Upatikanaji wa Tarehe</h3>
                <form method="GET" action="/stays/{stay.id}" style="display:flex; gap:10px; flex-wrap:wrap; margin-bottom:18px;">
                    <div><label style="font-size:11px;">Tarehe ya Kuingia:</label><input type="date" name="check_in" value="{check_in}" required style="padding:9px; border:1px solid #ccc; border-radius:8px;"></div>
                    <div><label style="font-size:11px;">Tarehe ya Kutoka:</label><input type="date" name="check_out" value="{check_out}" required style="padding:9px; border:1px solid #ccc; border-radius:8px;"></div>
                    <button type="submit" style="align-self:flex-end; background:#2c3e50; color:white; border:none; padding:10px 16px; border-radius:8px; font-weight:bold; cursor:pointer;">🔍 Angalia Vyumba Vilivyopo</button>
                </form>

                <form action="/stays/{stay.id}/book" method="POST">
                    <h3>2. Chagua Chumba &amp; Kamilisha Malipo</h3>
                    {room_cards}
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px; margin:14px 0;">
                        <div><label style="font-size:11px;">Check-in:</label><input type="date" name="check_in" value="{check_in}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                        <div><label style="font-size:11px;">Check-out:</label><input type="date" name="check_out" value="{check_out}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                        <div><label style="font-size:11px;">Jina Lako:</label><input type="text" name="customer_name" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                        <div><label style="font-size:11px;">Simu (07...):</label><input type="tel" name="phone_number" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:8px;"></div>
                    </div>
                    <button type="submit" style="width:100%; background:#27ae60; color:white; border:none; padding:13px; border-radius:8px; font-weight:bold; font-size:15px; cursor:pointer;">
                        📲 Lipia &amp; Hifadhi Chumba Sasa
                    </button>
                </form>
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """
@app.post("/stays/{product_id}/book")
async def submit_stay_booking(request: Request, product_id: int):
    try:
        form = await request.form()
        check_in = str(form.get("check_in") or "")
        check_out = str(form.get("check_out") or check_in)
        customer_name = str(form.get("customer_name") or "Mgeni").strip()
        phone_number = str(form.get("phone_number") or "").strip()

        try:
            d1 = datetime.strptime(check_in, "%Y-%m-%d")
            d2 = datetime.strptime(check_out, "%Y-%m-%d")
            nights = max(1, (d2 - d1).days)
        except Exception:
            nights = 1

        with Session(engine) as session:
            stay = session.get(Product, product_id)
            if not stay:
                return RedirectResponse("/", status_code=303)

            rooms = session.exec(select(HotelRoom).where(HotelRoom.product_id == stay.id)).all()
            total = 0.0
            picked_lines = []
            total_rooms_booked = 0
            first_room_id = None

            for r in rooms:
                raw = form.get(f"room_{r.id}")
                qty = int(raw) if (raw and str(raw).isdigit()) else 0
                if qty > 0:
                    already_taken = get_unavailable_units_for_range(session, stay.id, check_in, check_out, room_id=r.id)
                    rem_rooms = max(0, int(r.total_rooms or 1) - already_taken)
                    if qty > rem_rooms:
                        return HTMLResponse(
                            f"<script>alert('Samahani, {r.room_type} imebakiza vyumba {rem_rooms} tu kwa tarehe {check_in} hadi {check_out}.'); window.history.back();</script>",
                            status_code=400,
                        )
                    if first_room_id is None:
                        first_room_id = r.id
                    total += qty * float(r.rate_per_night) * nights
                    total_rooms_booked += qty
                    picked_lines.append(f"{r.room_type} x{qty}")
            if total <= 0:
                return HTMLResponse("<script>alert('Chagua angalau chumba kimoja!'); window.history.back();</script>", status_code=400)

            cust_email = get_signed_cookie(request, "customer_email")
            cust = session.exec(select(Customer).where(Customer.email == cust_email)).first() if cust_email else None
            if not cust:
                cust = session.exec(select(Customer)).first()
            if not cust:
                cust = Customer(
                    fullname=customer_name,
                    email=f"guest_{uuid.uuid4().hex[:6]}@gophigo.co.tz",
                    password="guest_checkout_only",
                )
                session.add(cust)
                session.commit()
                session.refresh(cust)

            fee = round(total * 0.10, 2)
            share = round(total - fee, 2)
            ref = f"STAY-{uuid.uuid4().hex[:6].upper()}"

            p = Purchase(
                customer_id=cust.id,
                author_id=stay.author_id,
                book_title=f"{stay.title}: {', '.join(picked_lines)} ({nights} usiku)",
                format_bought=stay.category,
                phone_number=phone_number,
                region=stay.region,
                reference=ref,
                status="pending",
                amount_paid=0.0,
                total_price=total,
                balance_due=total,
                room_id=first_room_id,
                check_in_date=check_in,
                check_out_date=check_out,
                nights=nights,
                rooms_booked=total_rooms_booked,
                gophigo_fee=fee,
                partner_share=share,
            )
            session.add(p)
            session.commit()
            session.refresh(p)

            try:
                session.execute(
                    text("UPDATE purchase SET product_id = :pid, event_date = :dt WHERE id = :id"),
                    {"pid": stay.id, "dt": check_in, "id": p.id},
                )
                session.commit()
            except Exception as db_err:
                session.rollback()
                print("Stay extra columns note:", db_err)

        return RedirectResponse(url=f"/stays/pay/{ref}", status_code=303)
    except Exception as exc:
        return HTMLResponse(
            f"<div style='max-width:600px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Tatizo Limetokea:</h3><pre>{exc}</pre></div>",
            status_code=500,
        )
@app.get("/stays/pay/{reference}", response_class=HTMLResponse)
def stay_payment_checkout_page(request: Request, reference: str, msg: str = "", err: str = ""):
    with Session(engine) as session:
        p = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
        if not p:
            return HTMLResponse(f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Hifadhi haikupatikana.</h2>{FOOTER}", status_code=404)

        # Soma deposit_percent ya Ukumbi/Mali (mfano 30%) au tumia 25% kwa Hoteli
        dep_pct = 30.0 if p.format_bought == "Hall" else 25.0
        prod_row = session.execute(
            text("SELECT product_id, payment_plan FROM purchase WHERE id = :id"),
            {"id": p.id},
        ).first()
        if prod_row and prod_row[0]:
            dp_meta = session.execute(
                text("SELECT deposit_percent FROM product WHERE id = :pid"),
                {"pid": prod_row[0]},
            ).first()
            if dp_meta and dp_meta[0]:
                dep_pct = float(dp_meta[0])

        gophigo_till = os.getenv("GOPHIGO_LIPA_NAMBA", "").strip()
        total_cost = float(p.total_price or p.amount_paid or 0)
        paid_so_far = float(p.amount_paid or 0)
        balance = max(0.0, total_cost - paid_so_far)
        pct = min(100.0, (paid_so_far / total_cost * 100.0) if total_cost > 0 else 0)

        min_installment = max(5000.0, round(total_cost * (dep_pct / 100.0), 0))
        suggested_installment = min(balance, min_installment)

        alert_box = ""
        if msg:
            alert_box = f'<div style="background:#dcfce7; border:1px solid #86efac; color:#166534; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:bold;">✅ {msg}</div>'
        elif err:
            alert_box = f'<div style="background:#fee2e2; border:1px solid #fca5a5; color:#991b1b; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:bold;">⚠️ {err}</div>'

        till_banner = ""
        if gophigo_till:
            till_banner = f"""
            <div style="background:#f0f7ff; border:1.5px solid #3b82f6; padding:13px 16px; border-radius:12px; margin-bottom:16px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div>
                    <div style="font-size:11px; font-weight:800; color:#1d4ed8; text-transform:uppercase;">🏪 LIPA NAMBA YA GOPHIGO (HIARI KAMA HUTUMII PUSH)</div>
                    <div style="font-size:18px; font-weight:900; color:#0f172a;">Lipa Namba: <span style="color:#16a34a;">{gophigo_till}</span> • Jina: <strong>GOPHIGO</strong></div>
                </div>
                <div style="font-size:12px; color:#475569;">Kumbukumbu: <strong>{p.reference}</strong></div>
            </div>
            """

        if balance <= 0 or p.status == "paid":
            action_section = f"""
            <div style="background:#dcfce7; border:2px solid #22c55e; padding:22px; border-radius:12px; text-align:center;">
                <h2 style="color:#15803d; margin:0 0 8px;">🎉 Malipo Yamekamilika 100%!</h2>
                <p style="margin:0 0 16px; color:#166534;">Hifadhi yako imethibitishwa rasmi. Kumbukumbu: <strong>{p.reference}</strong></p>
                <a href="/" style="display:inline-block; background:#2c3e50; color:white; padding:12px 26px; border-radius:8px; text-decoration:none; font-weight:bold; font-size:15px;">🛍️ Rudi Sokoni Sasa</a>
            </div>
            """
        else:
            action_section = f"""
            {till_banner}
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(260px, 1fr)); gap:16px; margin-top:12px;">
                <form action="/stays/pay/{p.reference}/charge" method="POST" style="background:#f0fdf4; border:2px solid #16a34a; padding:18px; border-radius:12px; display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <span style="background:#16a34a; color:white; padding:3px 10px; border-radius:20px; font-size:11px; font-weight:bold;">CHAGUO LA 1 • KAMILI (100%)</span>
                        <h3 style="margin:10px 0 6px; color:#14532d;">💳 Lipa Kiasi Chote</h3>
                        <p style="font-size:13px; color:#166534; margin:0 0 12px;">Kamilisha malipo yote mara moja upate uthibitisho papo hapo.</p>
                        <div style="font-size:20px; font-weight:900; color:#15803d; margin-bottom:12px;">TZS {balance:,.0f}</div>
                    </div>
                    <div>
                        <input type="hidden" name="pay_mode" value="full">
                        <input type="hidden" name="pay_amount" value="{int(balance)}">
                        <label style="font-size:11.5px; font-weight:bold; color:#14532d;">Namba Yako ya Simu ya Malipo (M-Pesa / Mixx / Airtel):</label>
                        <input type="tel" name="phone_number" value="{p.phone_number or ''}" placeholder="07..." required style="width:100%; padding:10px; border:1px solid #86efac; border-radius:8px; margin:4px 0 10px; font-weight:bold; box-sizing:border-box;">
                        <button type="submit" style="width:100%; background:#16a34a; color:white; border:none; padding:12px; border-radius:8px; font-weight:bold; font-size:14.5px; cursor:pointer;">
                            📲 Lipa Kiasi Chote Sasa
                        </button>
                    </div>
                </form>

                <form action="/stays/pay/{p.reference}/charge" method="POST" style="background:#fffbeb; border:2px solid #f59e0b; padding:18px; border-radius:12px; display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <span style="background:#f59e0b; color:#0f172a; padding:3px 10px; border-radius:20px; font-size:11px; font-weight:bold;">CHAGUO LA 2 • KIANZIO ({dep_pct:.0f}%) &amp; AWAMU</span>
                        <h3 style="margin:10px 0 6px; color:#78350f;">🎯 Lipa Polepole ({dep_pct:.0f}% Kianzio)</h3>
                        <p style="font-size:13px; color:#92400e; margin:0 0 10px;">Kianzio cha chini ni <strong>{dep_pct:.0f}% (TZS {min_installment:,.0f})</strong>, kisha malizia salio kabla ya {p.check_in_date}.</p>
                    </div>
                    <div>
                        <input type="hidden" name="pay_mode" value="installment">
                        <label style="font-size:11.5px; font-weight:bold; color:#78350f;">Kiasi Unacholipa Sasa (TZS):</label>
                        <input type="number" name="pay_amount" value="{int(suggested_installment)}" min="1000" max="{int(balance)}" step="500" required style="width:100%; padding:10px; border:1px solid #fcd34d; border-radius:8px; margin:4px 0 8px; font-weight:bold; font-size:15px; box-sizing:border-box;">
                        <label style="font-size:11.5px; font-weight:bold; color:#78350f;">Namba Yako ya Simu ya Malipo:</label>
                        <input type="tel" name="phone_number" value="{p.phone_number or ''}" placeholder="07..." required style="width:100%; padding:10px; border:1px solid #fcd34d; border-radius:8px; margin:4px 0 10px; font-weight:bold; box-sizing:border-box;">
                        <button type="submit" style="width:100%; background:#f59e0b; color:#0f172a; border:none; padding:12px; border-radius:8px; font-weight:900; font-size:14.5px; cursor:pointer;">
                            🎯 Lipa Polepole (TZS {suggested_installment:,.0f})
                        </button>
                    </div>
                </form>
            </div>

            <div style="margin-top:18px; text-align:center; background:#f8fafc; padding:14px; border-radius:10px; border:1px solid #e2e8f0;">
                <p style="margin:0 0 8px; font-size:13px; color:#475569;">Umeshaweka PIN kwenye simu yako? Bonyeza hapa chini kuthibitisha malipo:</p>
                <form action="/stays/pay/{p.reference}/confirm" method="POST" style="margin:0;">
                    <button type="submit" style="background:#2c3e50; color:#f1c40f; border:none; padding:10px 20px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:13.5px;">
                        🔄 Nimelipa — Hakiki Malipo Yangu
                    </button>
                </form>
            </div>
            """

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Malipo ({p.reference}) — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:740px; margin:30px auto; padding:0 15px;">
            {alert_box}
            <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 3px 14px rgba(0,0,0,0.08);">
                <span style="background:#2c3e50; color:#f1c40f; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">KUMBUKUMBU: {p.reference}</span>
                <h2 style="margin:10px 0 4px;">{p.book_title}</h2>
                <p style="color:#7f8c8d; font-size:13.5px; margin:0 0 14px;">Tarehe: <strong>{p.check_in_date}</strong></p>

                <div style="background:#ecf0f1; border-radius:10px; height:16px; overflow:hidden; margin:10px 0;">
                    <div style="background:#27ae60; width:{pct:.1f}%; height:100%;"></div>
                </div>
                <div style="display:flex; justify-content:space-between; font-size:13.5px; margin-bottom:14px;">
                    <span>Umelipa: <strong style="color:#27ae60;">TZS {paid_so_far:,.0f}</strong> ({pct:.0f}%)</span>
                    <span>Salio Lililobaki: <strong style="color:#e74c3c;">TZS {balance:,.0f}</strong> / TZS {total_cost:,.0f}</span>
                </div>

                {action_section}
            </div>
        </div>
        {FOOTER}
    </body>
    </html>
    """

@app.post("/stays/pay/{reference}/charge")
def trigger_stay_payment_charge(
    request: Request,
    reference: str,
    pay_mode: str = Form("full"),
    pay_amount: float = Form(...),
    phone_number: str = Form(...),
):
    from urllib.parse import quote
    import httpx

    try:
        with Session(engine) as session:
            p = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
            if not p:
                return RedirectResponse("/", status_code=303)

            total_cost = float(p.total_price or 0)
            paid_so_far = float(p.amount_paid or 0)
            balance = max(0.0, total_cost - paid_so_far)
            amt = min(balance, max(1000.0, float(pay_amount)))

            p.phone_number = phone_number.strip()
            p.is_installment = (pay_mode == "installment")
            p.escrow_held = amt
            p.payout_ref = ""

            norm_phone = _normalize_tz_phone(phone_number)
            snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()

            if not snippe_key:
                session.add(p)
                session.commit()
                err = "SNIPPE_API_KEY haipo kwenye Environment Variables za Render!"
                return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

            if not norm_phone or len(norm_phone) != 12:
                session.add(p)
                session.commit()
                err = f"Namba ya simu ({phone_number}) si sahihi. Andika kama 0712345678."
                return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

            cust_obj = session.get(Customer, p.customer_id) if p.customer_id else None
            cust_email = (
                cust_obj.email
                if (cust_obj and cust_obj.email and "@" in cust_obj.email and not cust_obj.email.startswith("guest_"))
                else "payments@gophigo.co.tz"
            )
            cust_full = (cust_obj.fullname if (cust_obj and cust_obj.fullname) else "Mteja Gophigo").strip()
            name_parts = cust_full.split()
            first_name = name_parts[0] if name_parts else "Mteja"
            last_name = name_parts[-1] if len(name_parts) > 1 else "Gophigo"

            try:
                snippe_payload = {
                    "payment_type": "mobile",
                    "details": {
                        "amount": int(round(amt)),
                        "currency": "TZS",
                    },
                    "phone_number": norm_phone,
                    "customer": {
                        "firstname": first_name,
                        "lastname": last_name,
                        "email": cust_email,
                    },
                    "webhook_url": "https://www.gophigo.co.tz/payments/webhook",
                    "metadata": {
                        "purchase_reference": str(reference),
                    },
                }                
                resp = httpx.post(
                    "https://api.snippe.sh/v1/payments",
                    json=snippe_payload,
                    headers={
                        "Authorization": f"Bearer {snippe_key}",
                        "Content-Type": "application/json",
                    },
                    timeout=20.0,
                )
                body = {}
                try:
                    body = resp.json()
                except Exception:
                    body = {"raw": resp.text[:250]}

                if resp.status_code in (200, 201):
                    data_obj = body.get("data") if isinstance(body.get("data"), dict) else body
                    snippe_tx_ref = str(data_obj.get("reference") or data_obj.get("id") or "")
                    tx_status = str(data_obj.get("status") or "").lower()
                    fail_reason = data_obj.get("failure_reason") or data_obj.get("message") or ""

                    if tx_status in ("failed", "cancelled", "rejected"):
                        session.add(p)
                        session.commit()
                        err = f"Snippe ilikataa muamala ({tx_status.upper()}): {fail_reason or str(data_obj)[:180]}"
                        return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

                    p.payout_ref = snippe_tx_ref
                    session.add(p)
                    session.commit()
                    msg = f"📲 USSD Push ya TZS {amt:,.0f} imetumwa kwenye {norm_phone}! Angalia simu yako uweke PIN (Ref: {snippe_tx_ref})."
                    return RedirectResponse(url=f"/stays/pay/{reference}?msg={quote(msg)}", status_code=303)
                else:
                    session.add(p)
                    session.commit()
                    err_detail = body.get("message") or body.get("error") or str(body)[:220]
                    err = f"Snippe Error (HTTP {resp.status_code}): {err_detail}"
                    return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

            except Exception as e:
                session.add(p)
                session.commit()
                err = f"Tatizo la mtandao kuunganisha Snippe: {e}"
                return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

    except Exception as exc:
        return HTMLResponse(
            f"<div style='max-width:600px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu ya Malipo:</h3><pre>{exc}</pre></div>",
            status_code=500,
        )

def _auto_split_90_10_payout(session: Session, p: Purchase, paid_chunk: float) -> str:
    import httpx
    gophigo_10 = round(paid_chunk * 0.10, 2)
    landlord_90 = round(paid_chunk - gophigo_10, 2)
    prod_row = session.execute(text("SELECT product_id FROM purchase WHERE id = :id"), {"id": p.id}).first()
    stay_prod = session.get(Product, prod_row[0]) if (prod_row and prod_row[0]) else None
    landlord = session.get(Author, p.author_id)
    pay_acc = (stay_prod.payout_account if (stay_prod and stay_prod.payout_account) else (landlord.payout_account if landlord else "")) or ""
    pay_name = (stay_prod.payout_account_name if (stay_prod and stay_prod.payout_account_name) else (landlord.payout_account_name if landlord else "Partner")) or "Partner"
    pay_method = (stay_prod.payout_method if (stay_prod and stay_prod.payout_method) else (landlord.payout_method if landlord else "")) or ""
    snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
    norm_dest = _normalize_tz_phone(pay_acc)
    if snippe_key and norm_dest and len(norm_dest) == 12 and "lipa namba" not in pay_method.lower() and "benki" not in pay_method.lower():
        try:
            r = httpx.post(
                "https://api.snippe.sh/v1/payouts/send",
                json={
                    "amount": int(landlord_90),
                    "channel": "mobile",
                    "recipient_phone": norm_dest,
                    "recipient_name": pay_name,
                    "narration": f"Gophigo 90% Payout {p.reference}",
                    "idempotency_key": f"SPLIT-{p.reference}-{uuid.uuid4().hex[:6]}",
                },
                headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                timeout=15.0,
            )
            if r.status_code in (200, 201):
                p.payout_status = "paid_out_90_10"
                return f"90% (TZS {landlord_90:,.0f}) imetumwa papo hapo kwa {pay_name}."
        except Exception as e:
            print("Auto 90/10 payout note:", e)
    p.payout_status = "split_90_10_queued"
    return f"Mgao wa 90% (TZS {landlord_90:,.0f}) na 10% (TZS {gophigo_10:,.0f}) umerekodiwa."


@app.api_route("/stays/pay/{reference}/confirm", methods=["GET", "POST"])
def confirm_stay_payment_step(reference: str):
    from urllib.parse import quote
    import httpx

    try:
        with Session(engine) as session:
            p = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
            if not p:
                return RedirectResponse("/", status_code=303)

            pending_chunk = float(p.escrow_held or 0)
            if pending_chunk <= 0:
                err = "Bonyeza kwanza 'Lipa Kiasi Chote Sasa' au 'Lipa Polepole Sasa' kutuma ombi la malipo kwenye simu yako."
                return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

            snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
            snippe_tx_ref = (p.payout_ref or "").strip()

            if not snippe_key or not snippe_tx_ref:
                err = "Hakuna muamala wa Snippe uliotumwa bado. Bonyeza 'Lipa Kiasi Chote' au 'Lipa Polepole' kwanza."
                return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

            is_verified_paid = False
            remote_state = "pending"
            try:
                check_res = httpx.get(
                    f"https://api.snippe.sh/v1/payments/{snippe_tx_ref}",
                    headers={"Authorization": f"Bearer {snippe_key}"},
                    timeout=15.0,
                )
                if check_res.status_code == 200:
                    c_body = check_res.json()
                    c_data = c_body.get("data") if isinstance(c_body.get("data"), dict) else c_body
                    remote_state = str(c_data.get("status") or "").lower()
                    if remote_state in ("completed", "paid", "success", "succeeded"):
                        is_verified_paid = True
                else:
                    remote_state = f"HTTP_{check_res.status_code}"
            except Exception as e:
                remote_state = f"ERR: {e}"

            if not is_verified_paid:
                err = f"Malipo bado hayajathibitishwa (Hali: {remote_state.upper()}). Kama umeweka PIN kwenye simu yako, subiri sekunde 5 kisha bonyeza tena."
                return RedirectResponse(url=f"/stays/pay/{reference}?err={quote(err)}", status_code=303)

            total_cost = float(p.total_price or 0)
            new_paid = min(total_cost, round(float(p.amount_paid or 0) + pending_chunk, 2))
            new_bal = max(0.0, round(total_cost - new_paid, 2))

            p.amount_paid = new_paid
            p.balance_due = new_bal
            p.escrow_held = 0.0
            p.payout_ref = ""
            p.gophigo_fee = round(new_paid * 0.10, 2)
            p.partner_share = round(new_paid - p.gophigo_fee, 2)
            split_note = _auto_split_90_10_payout(session, p, pending_chunk)

            if new_bal <= 0:
                p.status = "paid"
                msg = f"Hongera! Malipo ya TZS {pending_chunk:,.0f} yamethibitishwa. {split_note} Umekamilisha 100%!"
            else:
                p.status = "partially_paid"
                msg = f"Malipo ya awamu ya TZS {pending_chunk:,.0f} yamethibitishwa! {split_note} Salio lililobaki ni TZS {new_bal:,.0f}."
            session.add(p)
            session.commit()

        return RedirectResponse(url=f"/stays/pay/{reference}?msg={quote(msg)}", status_code=303)
    except Exception as exc:
        return HTMLResponse(
            f"<div style='max-width:600px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu Wakati wa Kuhakiki:</h3><pre>{exc}</pre></div>",
            status_code=500,
        )

@app.post("/author/restaurants/add")
async def author_add_restaurant(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/restaurants", status_code=303)

    form = await request.form()
    if str(form.get("accept_terms") or "") != "yes":
        return HTMLResponse(
            "<script>alert('❌ Lazima ukubali Vigezo na Masharti (Terms & Conditions) kabla ya kusajili mgahawa!'); window.history.back();</script>",
            status_code=400,
        )
    title = str(form.get("title") or "").strip()
    region = str(form.get("region") or "").strip()
    district = str(form.get("district") or "").strip()
    street_landmark = str(form.get("street_landmark") or "").strip()
    contact_phone = str(form.get("contact_phone") or "").strip()
    latitude = str(form.get("latitude") or "").strip()
    longitude = str(form.get("longitude") or "").strip()
    payout_method = str(form.get("payout_method") or "").strip()
    payout_account = str(form.get("payout_account") or "").strip()
    payout_account_name = str(form.get("payout_account_name") or "").strip()

    menu_names = form.getlist("menu_names")
    menu_tags = form.getlist("menu_tags")
    menu_prices = form.getlist("menu_prices")

    parsed_menu = []
    for idx, raw_n in enumerate(menu_names):
        n_clean = str(raw_n or "").strip()
        p_raw = str(menu_prices[idx] if idx < len(menu_prices) else "").strip()
        t_clean = str(menu_tags[idx] if idx < len(menu_tags) else "Main Dish").strip()
        if n_clean and p_raw:
            try:
                p_val = float(p_raw)
                if p_val > 0:
                    parsed_menu.append((n_clean, t_clean or "Main Dish", p_val))
            except ValueError:
                continue
    if str(form.get("accept_driver_terms") or "") != "yes":
      return HTMLResponse(
        "<script>alert('❌ Tafadhali kubali masharti ya Sera ya Zero Custody na Nauli ya Dereva kwanza.'); window.history.back();</script>",
        status_code=400,
       )
    if len(parsed_menu) < 3:
        return HTMLResponse(
            "<script>alert('❌ Tafadhali weka angalau vyakula au vinywaji 3 kwenye menyu yako kabla ya kuhifadhi mgahawa!'); window.history.back();</script>",
            status_code=400,
        )

    photos = form.getlist("photos")
    valid_photos = [p for p in photos if getattr(p, "filename", None)]
    if len(valid_photos) < 3:
        return HTMLResponse(
            "<script>alert('Tafadhali pakia picha zisizopungua 3 za mgahawa na vyakula!'); window.history.back();</script>",
            status_code=400,
        )

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/restaurants", status_code=303)

        # Zuia kujirudia (double-click submit)
        dup = session.exec(
            select(Product).where(
                Product.author_id == author.id,
                Product.category == "Restaurant",
                Product.title == title,
            )
        ).first()
        if dup:
            return RedirectResponse(url="/author/restaurants", status_code=303)

        uploaded_urls: list[str] = []
        for photo in valid_photos[:8]:
            up = cloudinary.uploader.upload(photo.file, folder="gophigo_restaurants", resource_type="image")
            if up.get("secure_url"):
                uploaded_urls.append(up["secure_url"])

        if len(uploaded_urls) < 3:
            return HTMLResponse(
                "<script>alert('Imeshindwa kupakia angalau picha 3. Jaribu tena.'); window.history.back();</script>",
                status_code=500,
            )

        author.payout_method = payout_method
        author.payout_account = payout_account
        author.payout_account_name = payout_account_name.title()
        session.add(author)

        full_district = f"{district} ({street_landmark})".strip(" ()") if street_landmark else district
        min_dish_price = min(x[2] for x in parsed_menu)

        rest = Product(
            author_id=author.id,
            title=title,
            ussd_short_name=title[:14],
            category="Restaurant",
            price=min_dish_price,
            cover_image=uploaded_urls[0],
            gallery_images=json.dumps(uploaded_urls),
            region=region,
            region_code=region[:3].upper(),
            district=full_district,
            payout_method=payout_method,
            payout_account=payout_account,
            payout_account_name=payout_account_name.title(),
            product_code=f"REST-{uuid.uuid4().hex[:6].upper()}",
            status="Draft",
        )
        session.add(rest)
        session.commit()
        session.refresh(rest)

        lat_val = float(latitude) if latitude else None
        lng_val = float(longitude) if longitude else None
        session.execute(
            text("UPDATE product SET latitude = :lat, longitude = :lng, contact_phone = :cp WHERE id = :pid"),
            {"lat": lat_val, "lng": lng_val, "cp": contact_phone or payout_account, "pid": rest.id},
        )

        for item_n, item_t, item_p in parsed_menu:
            session.add(
                RestaurantMenuItem(
                    product_id=rest.id,
                    item_name=item_n,
                    category_tag=item_t,
                    price=item_p,
                )
            )
        session.commit()

    return RedirectResponse(url="/author/restaurants", status_code=303)

@app.post("/author/restaurants/delete/{product_id}")
def author_delete_restaurant(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        rest = session.get(Product, product_id)
        if author and rest and rest.author_id == author.id and rest.category == "Restaurant":
            for m in session.exec(select(RestaurantMenuItem).where(RestaurantMenuItem.product_id == rest.id)).all():
                session.delete(m)
            session.delete(rest)
            session.commit()
    return RedirectResponse(url="/author/restaurants", status_code=303)
    
@app.get("/author/restaurants/edit/{product_id}", response_class=HTMLResponse)
def author_edit_restaurant_page(request: Request, product_id: int, msg: str = "", err: str = ""):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        rest = session.get(Product, product_id)
        if not author or not rest or rest.author_id != author.id or rest.category != "Restaurant":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        meta = session.execute(text("SELECT contact_phone FROM product WHERE id = :pid"), {"pid": rest.id}).first()
        c_phone = (meta[0] if meta else "") or rest.payout_account or ""
        menu_items = session.exec(select(RestaurantMenuItem).where(RestaurantMenuItem.product_id == rest.id)).all()

        region_opts = "".join(
            f'<option value="{reg}" {"selected" if rest.region == reg else ""}>{reg}</option>'
            for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
        )
        cur_districts = TZ_REGIONS_DISTRICTS.get(rest.region or "Dar es Salaam", [])
        dist_opts = "".join(
            f'<option value="{d}" {"selected" if (rest.district or "").startswith(d) else ""}>{d}</option>'
            for d in cur_districts
        )
        regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

        existing_menu_rows = ""
        for m in menu_items:
            existing_menu_rows += f"""
            <tr style="border-bottom:1px solid #eee;">
                <td style="padding:8px;"><strong>{str(m.item_name).replace("<", "&lt;")}</strong></td>
                <td style="padding:8px;">{str(m.category_tag or 'Main Dish').replace("<", "&lt;")}</td>
                <td style="padding:8px;">TZS {float(m.price or 0):,.0f}</td>
                <td style="padding:8px;">
                    <input type="file" id="menufile-{m.id}" accept="image/*" capture="environment" style="display:none;" onchange="uploadMenuItemPhoto({m.id}, this)">
                    <button type="button" onclick="document.getElementById('menufile-{m.id}').click()" style="background:#0f172a; color:#facc15; border:none; padding:4px 9px; border-radius:4px; font-size:11px; font-weight:bold; cursor:pointer;">📷 Picha</button>
                    <span id="menustatus-{m.id}" style="font-size:11px; font-weight:700; color:#16a34a; margin-left:4px;"></span>
                </td>
                <td style="padding:8px;">
                    <form action="/author/restaurants/delete-menu-item/{m.id}" method="POST" style="margin:0;">
                        <button type="submit" style="background:#e74c3c; color:white; border:none; padding:4px 9px; border-radius:4px; font-size:11px; cursor:pointer;">✕ Ondoa</button>
                    </form>
                </td>
            </tr>
            """

        banner = ""
        if msg:
            banner = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:bold;">✅ {str(msg).replace("<", "&lt;")}</div>'
        elif err:
            banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:bold;">⚠️ {str(err).replace("<", "&lt;")}</div>'

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Edit {rest.title} — Gophigo</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:860px; margin:25px auto; padding:0 15px;">
            {banner}
            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
                    <h2 style="margin:0;">✏️ Hariri Taarifa za Mgahawa: {str(rest.title).replace("<", "&lt;")}</h2>
                    <a href="/author/restaurants" style="color:#2980b9; font-weight:bold; text-decoration:none; font-size:13px;">← Rudi Nyuma</a>
                </div>

                <form action="/author/restaurants/edit/{rest.id}" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px;">
                    <div><label style="font-size:12px; font-weight:bold;">Jina la Mgahawa:</label><input type="text" name="title" value="{str(rest.title).replace('"', '&quot;')}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Mkoa:</label><select name="region" id="editRegSel" onchange="loadEditRestDists()" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px;">{region_opts}</select></div>
                    <div><label style="font-size:12px; font-weight:bold;">Wilaya:</label><select name="district" id="editDistSel" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px;">{dist_opts}</select></div>
                    <div><label style="font-size:12px; font-weight:bold;">Simu ya Mgahawa:</label><input type="tel" name="contact_phone" value="{c_phone}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Njia ya Malipo:</label><input type="text" name="payout_method" value="{rest.payout_method or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Lipa Namba / Akaunti:</label><input type="text" name="payout_account" value="{rest.payout_account or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Jina la Mpokeaji:</label><input type="text" name="payout_account_name" value="{rest.payout_account_name or ''}" required style="width:100%; padding:10px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <div><label style="font-size:12px; font-weight:bold;">Ongeza Picha Mpya (Hiari):</label><input type="file" name="new_photos" accept="image/*" multiple style="width:100%; padding:8px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box;"></div>
                    <button type="submit" style="grid-column:1 / -1; background:#27ae60; color:white; border:none; padding:12px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:15px;">💾 Hifadhi Mabadiliko ya Mgahawa</button>
                </form>
            </div>

            <div style="background:white; padding:24px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                <h3 style="margin-top:0;">🍲 Simamia Menyu ya {str(rest.title).replace("<", "&lt;")}</h3>

                <!-- Standardised Excel / CSV Form kwa Menyu ya Mgahawa (NJE YA fomu nyingine) -->
                <div style="background:#fffbeb; border:1.5px dashed #d97706; padding:14px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:16px;">
                    <div>
                        <strong style="font-size:13px; color:#92400e;">📋 Pakia Menyu Nyingi kwa Excel / CSV (Bila Picha Kwanza):</strong>
                        <div style="font-size:12px; color:#78350f;">Pakua fomu, ijaze, pakia hapa, kisha tumia kitufe cha <strong>📷 Picha</strong> kwenye kila chakula/kinywaji.</div>
                        <div style="margin-top:6px; display:flex; gap:8px; flex-wrap:wrap;">
                            <a href="/author/restaurants/template.xlsx" style="background:#0f172a; color:#facc15; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua Excel (.xls)</a>
                            <a href="/author/restaurants/template.csv" style="background:#334155; color:white; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:700; font-size:12.5px;">⬇️ Pakua CSV</a>
                        </div>
                    </div>
                    <form action="/author/restaurants/upload-file/{rest.id}" method="POST" enctype="multipart/form-data" style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:0;">
                        <input type="file" name="sheet_file" accept=".xls,.csv,.txt" required style="background:white; padding:6px; border:1px solid #cbd5e1; border-radius:6px; font-size:12.5px;">
                        <button type="submit" style="background:#d97706; color:white; border:none; padding:9px 15px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12.5px;">⬆️ Pakia Fomu ya Menyu</button>
                    </form>
                </div>

                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px; margin-bottom:18px;">
                    <thead><tr style="background:#f8f9fa;"><th style="padding:8px;">Chakula / Kinywaji</th><th style="padding:8px;">Kundi</th><th style="padding:8px;">Bei</th><th style="padding:8px;">Picha</th><th style="padding:8px;">Ondoa</th></tr></thead>
                    <tbody>{existing_menu_rows or '<tr><td colspan="5" style="padding:12px; color:#7f8c8d;">Hakuna menyu bado.</td></tr>'}</tbody>
                </table>

                <h4 style="margin:0 0 8px; color:#d35400;">+ Ongeza Vyakula / Vinywaji Vipya Kwenye Menyu</h4>
                <form action="/author/restaurants/add-menu" method="POST">
                    <input type="hidden" name="product_id" value="{rest.id}">
                    <div id="editMenuRows" style="display:grid; gap:8px; margin-bottom:10px;">
                        <div style="display:grid; grid-template-columns:2fr 1.2fr 1fr; gap:8px;">
                            <input type="text" name="item_names" placeholder="Jina la Chakula / Kinywaji" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                            <select name="category_tags" style="padding:9px; border:1px solid #ccc; border-radius:6px;"><option value="Main Dish">Chakula Kikuu</option><option value="Nyama & Bites">Nyama &amp; Bites</option><option value="Breakfast">Supu / Breakfast</option><option value="Drinks">Vinywaji</option></select>
                            <input type="number" name="prices" placeholder="Bei TZS" min="500" style="padding:9px; border:1px solid #ccc; border-radius:6px;">
                        </div>
                    </div>
                    <button type="submit" style="background:#e67e22; color:white; border:none; padding:11px 18px; border-radius:6px; font-weight:bold; cursor:pointer;">+ Hifadhi Kwenye Menyu</button>
                </form>
            </div>
        </div>
        <script>
        const EDIT_TZ = {regions_json};
        function loadEditRestDists() {{
            const reg = document.getElementById('editRegSel').value;
            const dSel = document.getElementById('editDistSel');
            dSel.innerHTML = '';
            (EDIT_TZ[reg] || []).forEach(d => {{
                const o = document.createElement('option');
                o.value = d; o.textContent = d;
                dSel.appendChild(o);
            }});
        }}

        async function uploadMenuItemPhoto(itemId, input) {{
            if (!input.files || !input.files.length) return;
            const st = document.getElementById('menustatus-' + itemId);
            if (st) st.textContent = '⏳ Inapakia...';
            const fd = new FormData();
            fd.append('item_photo', input.files[0]);
            try {{
                const res = await fetch('/author/restaurants/menu-photo-ajax/' + itemId, {{
                    method: 'POST',
                    body: fd
                }});
                const data = await res.json();
                if (data.ok) {{
                    if (st) st.textContent = '✅ Imepanda';
                }} else {{
                    if (st) st.textContent = '❌ Imeshindwa';
                }}
            }} catch (e) {{
                if (st) st.textContent = '❌ Tatizo la mtandao';
            }}
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """

@app.post("/author/restaurants/edit/{product_id}")
async def author_save_edited_restaurant(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    form = await request.form()
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        rest = session.get(Product, product_id)
        if author and rest and rest.author_id == author.id and rest.category == "Restaurant":
            rest.title = str(form.get("title") or rest.title).strip()
            rest.region = str(form.get("region") or rest.region).strip()
            rest.district = str(form.get("district") or rest.district).strip()
            rest.payout_method = str(form.get("payout_method") or rest.payout_method).strip()
            rest.payout_account = str(form.get("payout_account") or rest.payout_account).strip()
            rest.payout_account_name = str(form.get("payout_account_name") or rest.payout_account_name).strip()

            new_photos = [p for p in form.getlist("new_photos") if getattr(p, "filename", None)]
            if new_photos:
                cur_pics = json.loads(rest.gallery_images or "[]")
                for np in new_photos[:5]:
                    up = cloudinary.uploader.upload(np.file, folder="gophigo_restaurants", resource_type="image")
                    if up.get("secure_url"):
                        cur_pics.append(up["secure_url"])
                rest.gallery_images = json.dumps(cur_pics)
                if cur_pics:
                    rest.cover_image = cur_pics[0]

            session.add(rest)
            session.execute(
                text("UPDATE product SET contact_phone = :cp WHERE id = :pid"),
                {"cp": str(form.get("contact_phone") or rest.payout_account).strip(), "pid": rest.id},
            )
            session.commit()

    return RedirectResponse(url=f"/author/restaurants/edit/{product_id}", status_code=303)

@app.post("/author/restaurants/delete-menu-item/{item_id}")
def author_delete_menu_item(request: Request, item_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        item = session.get(RestaurantMenuItem, item_id)
        if author and item:
            rest = session.get(Product, item.product_id)
            if rest and rest.author_id == author.id:
                pid = rest.id
                session.delete(item)
                session.commit()
                return RedirectResponse(url=f"/author/restaurants/edit/{pid}", status_code=303)
    return RedirectResponse(url="/author/restaurants", status_code=303)

@app.post("/author/restaurants/add-menu")
async def author_add_restaurant_menu_item(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/restaurants", status_code=303)

    form = await request.form()
    product_id = int(form.get("product_id") or 0)
    names = form.getlist("item_names")
    tags = form.getlist("category_tags")
    prices = form.getlist("prices")

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        rest = session.get(Product, product_id)
        if author and rest and rest.author_id == author.id:
            for idx, raw_name in enumerate(names):
                clean_name = str(raw_name or "").strip()
                raw_price = str(prices[idx] if idx < len(prices) else "").strip()
                tag_val = str(tags[idx] if idx < len(tags) else "Main Dish").strip()
                if clean_name and raw_price:
                    try:
                        p_val = float(raw_price)
                        if p_val > 0:
                            session.add(
                                RestaurantMenuItem(
                                    product_id=rest.id,
                                    item_name=clean_name,
                                    category_tag=tag_val or "Main Dish",
                                    price=p_val,
                                )
                            )
                    except ValueError:
                        continue
            session.commit()

    return RedirectResponse(url=f"/author/restaurants/edit/{product_id}", status_code=303)

# ==============================================================================
# SUPERMARKETS & MADUKA (RETAIL, BULK CSV UPLOAD, VARIANTS & REGIONAL SHIPPING)
# ==============================================================================

def _calc_shop_shipping_fee(
    shipping_mode: str,
    dist_km: float,
    vehicle_type: str,
    total_weight_kg: float,
    dest_region: str,
    origin_region: str,
) -> tuple[float, str]:
    """Inakokotoa nauli ya duka: Umbali (Km) kwa ndani ya mkoa, au Uzito (Kg) & Kanda kwa mikoani."""
    if shipping_mode == "Pickup":
        return 0.0, "Pickup Dukani (Bure)"

    if shipping_mode == "Inter-Region":
        kg = max(1.0, float(total_weight_kg or 1.0))
        same_zone = (dest_region or "").strip().lower() == (origin_region or "").strip().lower()
        base_fee = 7000.0 if same_zone else 12000.0
        extra_kg = max(0.0, kg - 2.0)
        per_kg = 1500.0 if same_zone else 2500.0
        fee = round((base_fee + extra_kg * per_kg) / 500.0) * 500.0
        return float(fee), f"Parcel ya Mkoa kwenda {dest_region} ({kg:.1f} kg)"

    # Local Delivery (Dar es Salaam / Ndani ya Mkoa kwa Umbali Km)
    km = max(0.5, float(dist_km or 2.0))
    v = (vehicle_type or "Bodaboda").strip()
    if v == "Bajaji":
        base, per_km = 3500.0, 1300.0
    elif v == "Kirikuu / Van":
        base, per_km = 12000.0, 2500.0
    else:
        base, per_km = 2500.0, 900.0
    extra_km = max(0.0, km - 2.0)
    fee = round((base + extra_km * per_km) / 500.0) * 500.0
    return float(fee), f"{v} ({km:.1f} km)"


@app.get("/author/shops/template.csv")
def download_shop_standard_csv_template():
    csv_content = (
        "SKU,Jina_la_Bidhaa,Kundi,Kipimo,Rangi_Zilizopo,Bei_TZS,Idadi_Stock\n"
        "SM-001,Soda ya Chungwa 500ml,Vinywaji,Chupa,Standard,1000,100\n"
        "SM-002,T-Shirt ya Polo,Nguo,Pcs,\"Nyekundu, Nyeusi, Bluu\",15000,30\n"
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Standard_Product_Form.csv"},
    )

@app.get("/author/shops/template.xlsx")
def download_shop_standard_excel_template():
    xml_content = """<?xml version="1.0"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Worksheet ss:Name="Bidhaa_Gophigo">
  <Table>
   <Row>
    <Cell><Data ss:Type="String">SKU</Data></Cell>
    <Cell><Data ss:Type="String">Jina_la_Bidhaa</Data></Cell>
    <Cell><Data ss:Type="String">Kundi</Data></Cell>
    <Cell><Data ss:Type="String">Kipimo</Data></Cell>
    <Cell><Data ss:Type="String">Rangi_Zilizopo</Data></Cell>
    <Cell><Data ss:Type="String">Bei_TZS</Data></Cell>
    <Cell><Data ss:Type="String">Idadi_Stock</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">SM-001</Data></Cell>
    <Cell><Data ss:Type="String">Soda ya Chungwa 500ml</Data></Cell>
    <Cell><Data ss:Type="String">Vinywaji</Data></Cell>
    <Cell><Data ss:Type="String">Chupa</Data></Cell>
    <Cell><Data ss:Type="String">Standard</Data></Cell>
    <Cell><Data ss:Type="Number">1000</Data></Cell>
    <Cell><Data ss:Type="Number">100</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">SM-002</Data></Cell>
    <Cell><Data ss:Type="String">T-Shirt ya Polo</Data></Cell>
    <Cell><Data ss:Type="String">Nguo</Data></Cell>
    <Cell><Data ss:Type="String">Pcs</Data></Cell>
    <Cell><Data ss:Type="String">Nyekundu, Nyeusi, Bluu</Data></Cell>
    <Cell><Data ss:Type="Number">15000</Data></Cell>
    <Cell><Data ss:Type="Number">30</Data></Cell>
   </Row>
  </Table> 
 </Worksheet>
</Workbook>"""
    return Response(
        content=xml_content.strip(),
        media_type="application/vnd.ms-excel",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Standard_Product_Form.xls"},
    )

@app.get("/author/shops", response_class=HTMLResponse)
def author_shops_page(request: Request, msg: str = "", err: str = "", period: str = "month"):
    nav_html = get_navbar(request) if "get_navbar" in globals() and callable(get_navbar) else ""
    footer_html = globals().get("FOOTER", "")
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/shops", status_code=303)

    try:
        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author:
                return RedirectResponse(url="/login?next=/author/shops", status_code=303)

            all_products = session.exec(select(Product).where(Product.author_id == author.id)).all()
            shops = [p for p in all_products if (getattr(p, "category", None) or "").strip().lower() == "shop"]
            shops.sort(key=lambda x: int(getattr(x, "id", 0) or 0), reverse=True)

            shop_rows_html = []
            for sh in shops:
                sh_id = int(getattr(sh, "id", 0) or 0)
                sh_title = str(getattr(sh, "title", None) or "Untitled Shop").replace("<", "&lt;").replace(">", "&gt;")
                loc_parts = [str(getattr(sh, "region", None) or "").strip(), str(getattr(sh, "district", None) or "").strip()]
                sh_loc = (" - ".join([x for x in loc_parts if x]) or "-").replace("<", "&lt;").replace(">", "&gt;")

                raw_status = str(getattr(sh, "status", None) or "Draft").strip()
                st_lower = raw_status.lower()
                if st_lower in ("approved", "active"):
                    status_label, status_color, status_bg = "Approved", "#16a34a", "#dcfce7"
                elif "pending" in st_lower:
                    status_label, status_color, status_bg = "Pending Admin Approval", "#b45309", "#fef3c7"
                else:
                    status_label, status_color, status_bg = "Draft", "#334155", "#e2e8f0"

                photo_count = len(_parse_shop_gallery(sh)) if "_parse_shop_gallery" in globals() else 0
                try:
                    items_count = len(session.exec(select(ShopItem).where(ShopItem.product_id == sh_id)).all())
                except Exception:
                    items_count = 0

                shop_rows_html.append(
                    f"""
                    <div style="border:1px solid #cbd5e1; border-radius:12px; padding:16px; margin-bottom:12px; background:#fff; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
                        <div>
                            <div style="font-size:16.5px; font-weight:700; color:#0f172a;">{sh_title}</div>
                            <div style="font-size:12.5px; color:#64748b; margin-top:4px;">
                                📍 {sh_loc} • 🖼️ Picha: <strong>{photo_count}</strong> • 📦 Bidhaa: <strong>{items_count}</strong>
                            </div>
                        </div>
                        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                            <a href="/author/shops/edit/{sh_id}" style="background:#2563eb; color:white; padding:8px 13px; border-radius:7px; text-decoration:none; font-size:12.5px; font-weight:700;">✏️ Edit Duka</a>
                            <a href="/author/shops/manage/{sh_id}" style="background:#0f172a; color:#facc15; padding:8px 13px; border-radius:7px; text-decoration:none; font-size:12.5px; font-weight:700;">📦 Bidhaa, Bei &amp; Stock</a>
                            <span style="background:{status_bg}; color:{status_color}; padding:7px 12px; border-radius:999px; font-size:12px; font-weight:800; border:1px solid {status_color};">
                                {status_label}
                            </span>
                        </div>
                    </div>
                    """
                )

            shop_orders = session.exec(
                select(Purchase)
                .where(Purchase.author_id == author.id, Purchase.format_bought == "Shop")
                .order_by(Purchase.id.desc())
            ).all()

            shop_order_rows = []
            for o in shop_orders[:30]:
                extra = session.execute(
                    text(
                        "SELECT fulfillment_type, vehicle_type, delivery_address, order_details, "
                        "rider_name, rider_phone, delivery_status, delivery_fare FROM purchase WHERE id = :pid"
                    ),
                    {"pid": o.id},
                ).first()
                f_type = (extra[0] if extra else "Local") or "Local"
                v_type = (extra[1] if extra else "Bodaboda") or "Bodaboda"
                addr = (extra[2] if extra else "-") or "-"
                details = (extra[3] if extra else o.book_title) or o.book_title
                r_name = extra[4] if extra else None
                r_phone = extra[5] if extra else None
                d_status = (extra[6] if extra else "preparing") or "preparing"
                d_fare = float((extra[7] if extra else 0) or 0)

                adv_amt = round(float(o.partner_share or 0) * 0.25, 0)
                esc_amt = round(float(o.partner_share or 0) * 0.75, 0)

                if d_status == "delivered":
                    pin_block = '<div style="color:#16a34a; font-weight:800; font-size:12.5px; margin-top:6px;">✅ Imekamilika (PIN Imethibitishwa)</div>'
                else:
                    pin_block = f"""
                    <form action="/author/orders/confirm-pin" method="POST" style="display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-top:8px;">
                        <input type="hidden" name="reference" value="{o.reference}">
                        <input type="hidden" name="next_url" value="/author/shops">
                        <input type="text" name="otp_pin" maxlength="4" pattern="[0-9]{{4}}" placeholder="PIN ya mteja" required
                               style="padding:6px 8px; border:1px solid #cbd5e1; border-radius:6px; width:115px; font-weight:800; text-align:center;">
                        <button type="submit" style="background:#16a34a; color:white; border:none; padding:6px 11px; border-radius:6px; font-weight:700; cursor:pointer; font-size:12px;">
                            ✓ Kamilisha Delivery
                        </button>
                    </form>
                    """

                rider_info = (
                    f'<div style="font-size:12px; color:#334155;">🏍️ <strong>{r_name or v_type}</strong> ({r_phone or "-"})</div>'
                    if (r_name or r_phone)
                    else f'<div style="font-size:12px; color:#64748b;">Usafiri: {f_type} • {v_type}</div>'
                )

                shop_order_rows.append(
                    f"""
                    <tr>
                        <td style="padding:10px; border-bottom:1px solid #e2e8f0; vertical-align:top;">
                            <strong>#{o.reference}</strong> • <span style="font-size:11.5px; font-weight:700; color:#d97706;">{d_status.upper()}</span><br>
                            <small style="color:#64748b;">Mahali: {str(addr).replace("<", "&lt;")}</small>
                            <div style="font-size:12.5px; margin-top:4px; color:#0f172a;">{str(details).replace("<", "&lt;")}</div>
                        </td>
                        <td style="padding:10px; border-bottom:1px solid #e2e8f0; vertical-align:top; font-size:12.5px;">
                            Jumla: <strong>TZS {float(o.amount_paid or 0):,.0f}</strong><br>
                            Advance (25%): <strong style="color:#16a34a;">TZS {adv_amt:,.0f}</strong><br>
                            Escrow (75%): <strong>TZS {esc_amt:,.0f}</strong><br>
                            Nauli: TZS {d_fare:,.0f}
                        </td>
                        <td style="padding:10px; border-bottom:1px solid #e2e8f0; vertical-align:top;">
                            {rider_info}
                            {pin_block}
                        </td>
                    </tr>
                    """
                )

            shop_orders_html = f"""
            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-top:24px; overflow-x:auto;">
                <h3 style="margin:0 0 12px; color:#0f172a;">🧾 Oda za Duka / Supermarket &amp; Uthibitisho wa PIN</h3>
                <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13.5px;">
                    <thead>
                        <tr style="background:#f8fafc; border-bottom:2px solid #e2e8f0;">
                            <th style="padding:10px;">Oda &amp; Bidhaa</th>
                            <th style="padding:10px;">Kiasi &amp; Mgao</th>
                            <th style="padding:10px;">Thibitisha PIN</th>
                        </tr>
                    </thead>
                    <tbody>
                        {"".join(shop_order_rows) or '<tr><td colspan="3" style="padding:16px; text-align:center; color:#64748b;">Bado hakuna oda ya duka iliyoingia.</td></tr>'}
                    </tbody>
                </table>
            </div>
            """

            saved_phone = str(getattr(author, "payout_account", None) or getattr(author, "phone_number", None) or "").replace('"', "&quot;")
            saved_name = str(getattr(author, "payout_account_name", None) or getattr(author, "fullname", None) or "").replace('"', "&quot;")

        region_options = "".join(
            f'<option value="{reg}" {"selected" if reg == "Dar es Salaam" else ""}>{reg}</option>'
            for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
        )
        default_districts = "".join(
            f'<option value="{d}">{d}</option>'
            for d in TZ_REGIONS_DISTRICTS.get("Dar es Salaam", [])
        )
        regions_json = json.dumps(TZ_REGIONS_DISTRICTS)

        banner = ""
        if msg:
            banner = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">✅ {str(msg).replace("<", "&lt;")}</div>'
        elif err:
            banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:700;">⚠️ {str(err).replace("<", "&lt;")}</div>'

        list_block = (
            "".join(shop_rows_html)
            if shop_rows_html
            else '<p style="color:#64748b; background:white; padding:18px; border-radius:10px; border:1px solid #e2e8f0;">Bado hujasajili duka au supermarket yoyote. Tumia fomu iliyo hapo juu kuanza.</p>'
        )

        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Supermarkets &amp; Maduka — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {nav_html}
    <div style="max-width:980px; margin:28px auto; padding:0 15px;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:16px;">
            <h2 style="margin:0; color:#0f172a;">🛒 Supermarkets &amp; Maduka</h2>
            <a href="/author/menu" style="background:#0f172a; color:white; padding:9px 15px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:700;">⬅️ Menu Kuu ya Huduma</a>
        </div>

        {banner}

        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:26px;">
            <h3 style="margin:0 0 6px; color:#0f172a;">➕ Sajili Duka au Supermarket Mpya</h3>
            <p style="color:#64748b; font-size:13px; margin:0 0 16px;">Jaza fomu hii kuanza duka lako (linaanza kama <strong>Draft</strong> na unaweza kuongeza bidhaa, bei, stock na picha kabla ya kutuma kwa Admin).</p>

            <form action="/author/shops/add" method="POST" enctype="multipart/form-data" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px;">
                <input type="text" name="title" placeholder="Jina la Duka / Supermarket" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <select name="region" id="shopRegSelect" onchange="updateShopDistricts()" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    {region_options}
                </select>
                <select name="district" id="shopDistSelect" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                    {default_districts}
                </select>
                <input type="text" name="street_landmark" placeholder="Mtaa / Kata (mfano: Mjimwema)" style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                <input type="tel" name="contact_phone" value="{saved_phone}" placeholder="Simu ya Duka (07...)" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">

                <div style="grid-column:1 / -1; background:#eef9f1; padding:12px; border-radius:8px; border:1px solid #b7e4c7; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <div>
                        <strong style="font-size:13px; color:#1b4332;">📍 GPS ya Duka (Hiari kwa kupima umbali wa delivery):</strong>
                        <div id="shopGpsText" style="font-size:12px; color:#2d6a4f;">Bonyeza kitufe kupima GPS ya duka</div>
                    </div>
                    <input type="hidden" name="latitude" id="shopLatInp">
                    <input type="hidden" name="longitude" id="shopLngInp">
                    <button type="button" onclick="getShopGps()" style="background:#2d6a4f; color:white; border:none; padding:8px 14px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12.5px;">📍 Pima GPS</button>
                </div>

                <div style="grid-column:1 / -1; background:#f8fafc; padding:12px; border-radius:8px; border:1px solid #e2e8f0;">
                    <strong style="font-size:13px; color:#0f172a; display:block; margin-bottom:8px;">💳 Taarifa za Kupokea Malipo:</strong>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(195px, 1fr)); gap:10px;">
                        <select name="payout_method" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px; background:white;">
                            <option value="Lipa Namba - M-Pesa">Lipa Namba - M-Pesa</option>
                            <option value="Lipa Namba - Mixx by Yas">Lipa Namba - Mixx by Yas</option>
                            <option value="Lipa Namba - Airtel Money">Lipa Namba - Airtel Money</option>
                            <option value="Lipa Namba - Benki (TANQR)">Lipa Namba - Benki (TANQR)</option>
                            <option value="Simu - M-Pesa">Simu - M-Pesa</option>
                            <option value="Benki - CRDB">Benki - CRDB</option>
                            <option value="Benki - NMB">Benki - NMB</option>
                        </select>
                        <input type="text" name="payout_account" value="{saved_phone}" placeholder="Lipa Namba / Simu / Akaunti" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                        <input type="text" name="payout_account_name" value="{saved_name}" placeholder="Jina la Mpokeaji" required style="padding:10px; border:1px solid #cbd5e1; border-radius:7px;">
                    </div>
                </div>

                <div style="grid-column:1 / -1; background:#f0fdf4; padding:14px; border-radius:8px; border:1.5px dashed #16a34a;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                        <label style="font-size:13px; font-weight:700; color:#14532d;">📸 Picha za Duka / Supermarket (Angalau 3):</label>
                        <span id="newShopPhotoBadge" style="background:#dc2626; color:white; padding:4px 10px; border-radius:999px; font-size:12px; font-weight:700;">Picha: 0 (Zinahitajika 3+)</span>
                    </div>
                    <input type="file" id="newShopHiddenPhotos" name="photos" accept="image/*" multiple style="display:none;">
                    <input type="file" id="newShopPicker" accept="image/*" multiple style="display:none;">
                    <button type="button" onclick="document.getElementById('newShopPicker').click()" style="background:#16a34a; color:white; border:none; padding:9px 15px; border-radius:7px; font-weight:700; cursor:pointer; font-size:12.5px;">+ Chagua Picha za Duka (3+)</button>
                    <div id="newShopPreview" style="display:flex; flex-wrap:wrap; gap:10px; margin-top:10px;"></div>
                </div>

                <div style="grid-column:1 / -1; background:#fffbeb; border:1.5px solid #f59e0b; padding:12px 14px; border-radius:8px; display:flex; align-items:flex-start; gap:10px;">
                    <input type="checkbox" id="acceptShopTerms" name="accept_terms" value="yes" required style="margin-top:3px; width:18px; height:18px; cursor:pointer;">
                    <label for="acceptShopTerms" style="font-size:12.5px; color:#78350f; line-height:1.5; cursor:pointer;">
                        <strong>Vigezo na Masharti:</strong> Ninathibitisha kuwa taarifa, bei, na picha za duka ni sahihi na nitawajibika kikamilifu kwa oda za wateja.
                    </label>
                </div>

                <button type="submit" style="grid-column:1 / -1; background:#16a34a; color:white; border:none; padding:13px; border-radius:8px; font-weight:800; font-size:15px; cursor:pointer;">
                    💾 Hifadhi Duka (Draft) &amp; Endelea Kwenye Bidhaa ➔
                </button>
            </form>
        </div>

        <h3 style="margin:0 0 12px; color:#0f172a;">📋 Orodha ya Supermarkets &amp; Maduka Yako</h3>
        {list_block}

        {shop_orders_html}
    </div>

    <script>
    const SHOP_TZ_MAP = {regions_json};
    function updateShopDistricts() {{
        const reg = document.getElementById('shopRegSelect').value;
        const distSel = document.getElementById('shopDistSelect');
        distSel.innerHTML = '';
        (SHOP_TZ_MAP[reg] || []).forEach(d => {{
            const opt = document.createElement('option');
            opt.value = d;
            opt.textContent = d;
            distSel.appendChild(opt);
        }});
    }}

    function getShopGps() {{
        const st = document.getElementById('shopGpsText');
        if (!navigator.geolocation) {{
            st.textContent = 'Kivinjari hakina GPS.';
            return;
        }}
        st.textContent = 'Inatafuta GPS...';
        navigator.geolocation.getCurrentPosition(pos => {{
            document.getElementById('shopLatInp').value = pos.coords.latitude.toFixed(6);
            document.getElementById('shopLngInp').value = pos.coords.longitude.toFixed(6);
            st.textContent = '✅ GPS Imepatikana: ' + pos.coords.latitude.toFixed(5) + ', ' + pos.coords.longitude.toFixed(5);
        }}, () => {{
            st.textContent = '⚠️ Ruhusu Location ili kupata GPS.';
        }});
    }}

    (function() {{
        const picker = document.getElementById('newShopPicker');
        const hiddenInp = document.getElementById('newShopHiddenPhotos');
        const grid = document.getElementById('newShopPreview');
        const badge = document.getElementById('newShopPhotoBadge');
        let filesList = [];

        function renderPreviews() {{
            const dt = new DataTransfer();
            filesList.forEach(f => dt.items.add(f));
            hiddenInp.files = dt.files;

            if (filesList.length >= 3) {{
                badge.style.background = '#16a34a';
                badge.textContent = '✅ Picha: ' + filesList.length + ' (Tayari!)';
            }} else {{
                badge.style.background = '#dc2626';
                badge.textContent = 'Picha: ' + filesList.length + ' (Zinahitajika 3+)';
            }}

            grid.innerHTML = '';
            filesList.forEach((file, idx) => {{
                const box = document.createElement('div');
                box.style.cssText = 'position:relative; width:82px; height:82px; border-radius:8px; overflow:hidden; border:1px solid #cbd5e1;';
                box.innerHTML = '<img src="' + URL.createObjectURL(file) + '" style="width:100%; height:100%; object-fit:cover;"><button type="button" style="position:absolute; top:2px; right:2px; background:#dc2626; color:white; border:none; width:19px; height:19px; border-radius:50%; cursor:pointer; font-size:11px;">✕</button>';
                box.querySelector('button').onclick = () => {{
                    filesList.splice(idx, 1);
                    renderPreviews();
                }};
                grid.appendChild(box);
            }});
        }}

        picker.addEventListener('change', () => {{
            Array.from(picker.files).forEach(f => {{
                if (filesList.length < 8) filesList.push(f);
            }});
            picker.value = '';
            renderPreviews();
        }});
    }})();
    </script>
    {footer_html}
</body>
</html>"""
        return HTMLResponse(content=html, status_code=200)
    except Exception as exc:
        return HTMLResponse(
            content=f"{nav_html}<div style='max-width:720px; margin:30px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu Kwenye /author/shops</h3><pre>{str(exc).replace('<', '&lt;')}</pre></div>{footer_html}",
            status_code=500,
        )

        
@app.post("/author/shops/update-item/{item_id}")
def author_update_shop_item(
    request: Request,
    item_id: int,
    price: float = Form(...),
    stock_qty: int = Form(...),
):
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        it = session.get(ShopItem, item_id)
        if not author or not it:
            return HTMLResponse("<h1>Not found</h1>", status_code=404)
        shop = session.get(Product, it.product_id)
        if not shop or shop.author_id != author.id:
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        if price > 0:
            it.price = float(price)
        it.stock_qty = max(0, int(stock_qty))
        session.add(it)
        session.commit()
        shop_id = shop.id

    return RedirectResponse(
        url=f"/author/shops/manage/{shop_id}?msg={quote('Bei na idadi ya bidhaa vimesasishwa!')}",
        status_code=303,
    )

        
@app.post("/author/shops/add")
async def author_add_shop(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/shops", status_code=303)

    try:
        form = await request.form()
        if str(form.get("accept_terms") or "") != "yes":
            return HTMLResponse(
                "<script>alert('❌ Lazima ukubali Vigezo na Masharti!'); window.history.back();</script>",
                status_code=400,
            )

        photos = [p for p in form.getlist("photos") if getattr(p, "filename", None)]
        if str(form.get("accept_driver_terms") or "") != "yes":
              return HTMLResponse(
                 "<script>alert('❌ Tafadhali kubali masharti ya Sera ya Zero Custody na Nauli ya Dereva kwanza.'); window.history.back();</script>",
                 status_code=400,
            )
        if len(photos) < 3:
            return HTMLResponse(
                "<script>alert('Pakia picha zisizopungua 3 za duka!'); window.history.back();</script>",
                status_code=400,
            )

        title = str(form.get("title") or "").strip()
        region = str(form.get("region") or "").strip()
        district = str(form.get("district") or "").strip()
        street = str(form.get("street_landmark") or "").strip()
        full_district = f"{district} ({street})".strip(" ()") if street else district

        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author:
                return RedirectResponse(url="/login", status_code=303)

            existing_shop = session.exec(
                select(Product).where(
                    Product.author_id == author.id,
                    Product.category == "Shop",
                    Product.title == title,
                )
            ).first()
            if existing_shop:
                return RedirectResponse(url=f"/author/shops/manage/{existing_shop.id}", status_code=303)

            uploaded_urls = []
            for ph in photos[:8]:
                up = cloudinary.uploader.upload(ph.file, folder="gophigo_shops", resource_type="image")
                if up.get("secure_url"):
                    uploaded_urls.append(up["secure_url"])

            if len(uploaded_urls) < 3:
                return HTMLResponse(
                    "<script>alert('Imeshindwa kupakia picha 3. Jaribu tena.'); window.history.back();</script>",
                    status_code=500,
                )

            shop = Product(
                author_id=author.id,
                title=title,
                ussd_short_name=title[:14],
                category="Shop",
                price=1000.0,
                cover_image=uploaded_urls[0],
                gallery_images=json.dumps(uploaded_urls),
                region=region,
                region_code=region[:3].upper(),
                district=full_district,
                payout_method=str(form.get("payout_method") or "").strip(),
                payout_account=str(form.get("payout_account") or "").strip(),
                payout_account_name=str(form.get("payout_account_name") or "").strip().title(),
                product_code=f"SHOP-{uuid.uuid4().hex[:6].upper()}",
                status="Draft",
            )
            session.add(shop)
            session.commit()
            session.refresh(shop)
            shop_id = int(shop.id)

            lat_s = str(form.get("latitude") or "").strip()
            lng_s = str(form.get("longitude") or "").strip()
            try:
                lat_val = float(lat_s) if lat_s else None
            except ValueError:
                lat_val = None
            try:
                lng_val = float(lng_s) if lng_s else None
            except ValueError:
                lng_val = None

            session.execute(
                text("UPDATE product SET latitude = :lat, longitude = :lng, contact_phone = :cp WHERE id = :pid"),
                {
                    "lat": lat_val,
                    "lng": lng_val,
                    "cp": str(form.get("contact_phone") or shop.payout_account).strip(),
                    "pid": shop_id,
                },
            )
            session.commit()

        return RedirectResponse(url=f"/author/shops/manage/{shop_id}", status_code=303)
    except Exception as exc:
        return HTMLResponse(
            f"<div style='max-width:600px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu ya Kusajili Duka:</h3><pre>{exc}</pre></div>",
            status_code=500,
        )

@app.get("/author/shops/manage/{product_id}", response_class=HTMLResponse)
def author_manage_shop_items_page(request: Request, product_id: int, msg: str = "", err: str = ""):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first() 
        shop = session.get(Product, product_id)
        if not author or not shop or shop.author_id != author.id or shop.category != "Shop":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        items = session.exec(
            select(ShopItem).where(ShopItem.product_id == shop.id).order_by(ShopItem.id.desc())
        ).all()

        media_cards = ""
        missing_photos = 0
        for it in items:
            if not it.image_url:
                missing_photos += 1
            initials = "".join([w[0].upper() for w in it.item_name.split()[:2]]) or "GP"
            preview_inner = (
                f'<img src="{it.image_url}" alt="{it.item_name}" style="width:100%; height:100%; object-fit:contain;">'
                if it.image_url
                else f'<span>{initials}</span>'
            )
            variant_label = it.variants if (it.variants and it.variants.lower() != "standard") else "Standard"
            sku_badge = f" • {it.sku}" if getattr(it, "sku", None) else ""
            status_dot = "✅ Picha Ipo" if it.image_url else "📷 Bado Picha"
            btn_bg = "#0f172a" if it.image_url else "#16a34a"

            media_cards += f"""
            <div style="background:white; border:1px solid #cbd5e1; border-radius:10px; padding:12px; text-align:center; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    <div id="preview-{it.id}" style="width:100%; height:135px; background:#ecfdf5; border:1px dashed #6ee7b7; border-radius:8px; display:flex; align-items:center; justify-content:center; overflow:hidden; margin-bottom:8px; color:#065f46; font-weight:900; font-size:26px;">
                        {preview_inner}
                    </div>
                    <div style="font-size:11px; color:#64748b; font-weight:700;">{it.category_tag}{sku_badge} • {status_dot}</div>
                    <strong style="display:block; font-size:14px; color:#0f172a; margin:4px 0;">{it.item_name}</strong>
                    <div style="display:inline-block; background:#f1f5f9; color:#334155; padding:3px 9px; border-radius:12px; font-size:11.5px; font-weight:700; margin-bottom:8px;">
                        Rangi/Aina: {variant_label} • TZS {it.price:,.0f}
                    </div>
                </div>
                <div style="display:flex; gap:6px; justify-content:center; margin-top:6px;">
                    <input type="file" id="file-{it.id}" accept="image/*" capture="environment" style="display:none;" onchange="uploadShopItemPhoto({it.id}, this)">
                    <button type="button" onclick="document.getElementById('file-{it.id}').click()" style="flex:1; background:{btn_bg}; color:white; border:none; padding:8px 10px; border-radius:7px; font-weight:bold; cursor:pointer; font-size:12.5px;">
                        📷 {"Badili Picha" if it.image_url else "Pakia Picha"}
                    </button>
                    <form action="/author/shops/delete-item/{it.id}" method="POST" onsubmit="return confirm('Futa bidhaa hii?');" style="margin:0;">
                        <button type="submit" style="background:#fee2e2; color:#dc2626; border:none; padding:8px 10px; border-radius:7px; font-weight:bold; cursor:pointer; font-size:12px;">✕</button>
                    </form>
                </div>
            </div>
            """

        shop_status = getattr(shop, "status", None) or "Draft"
        status_color = "#16a34a" if str(shop_status).lower() == "approved" else ("#d97706" if "pending" in str(shop_status).lower() else "#334155")

        banner = ""
        if msg:
            banner = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:bold;">✅ {msg}</div>'
        elif err:
            banner = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:10px; margin-bottom:16px; font-weight:bold;">⚠️ {err}</div>'

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Bidhaa &amp; Picha: {shop.title} — Gophigo</title>
    </head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:1020px; margin:25px auto; padding:0 15px;">
            {banner}

            <div style="background:#f8fafc; border:1.5px solid #cbd5e1; border-radius:12px; padding:16px; margin-bottom:20px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
                <div>
                    <div style="font-size:13px; font-weight:700; color:#334155;">
                        Hali ya Duka: <span style="color:{status_color}; font-weight:800;">{shop_status}</span>
                    </div>
                    <div style="font-size:12.5px; color:#64748b; margin-top:3px;">
                        Kazi yako inahifadhiwa kama <strong>Draft</strong> ulipoishia. Haliendi kwa Admin hadi ubonyeze <strong>Submit to Admin</strong>.
                    </div>
                </div>
                <form action="/author/shops/submit/{shop.id}" method="POST" style="margin:0;">
                    <button type="submit" style="background:#16a34a; color:white; border:none; padding:11px 18px; border-radius:8px; font-weight:700; cursor:pointer; font-size:13.5px;">
                        🚀 Submit to Admin
                    </button>
                </form>
            </div>

            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:16px;">
                <div>
                    <h2 style="margin:0;">📦 {shop.title} — Usimamizi wa Bidhaa</h2>
                    <small style="color:#64748b;">Jumla ya Bidhaa/Rangi: <strong>{len(items)}</strong> • Zinazosubiri Picha: <strong style="color:#dc2626;">{missing_photos}</strong></small>
                </div>
                <div style="display:flex; gap:10px;">
                    <a href="/shop/{shop.id}" target="_blank" style="background:#16a34a; color:white; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:bold;">👁️ Angalia Duka</a>
                    <a href="/author/shops" style="background:#e2e8f0; color:#0f172a; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:bold;">← Rudi Kwenye Maduka</a>
                </div>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:24px; border-top:4px solid #16a34a;">
                <h3 style="margin:0 0 6px; color:#14532d;">📋 Hatua ya 1: Jaza Bidhaa Zako (Bila Picha Kwanza)</h3>
                <p style="font-size:13px; color:#475569; margin:0 0 14px;">
                    Jaza jedwali hapa chini moja kwa moja (tenganisha rangi kwa koma kama <strong>Nyekundu, Nyeusi</strong>) <strong>AU</strong> pakua fomu yetu, ijaze kwenye Excel kisha ipande hapa:
                </p>

                <div style="background:#f0fdf4; border:1.5px dashed #16a34a; padding:14px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:16px;">
                    <div>
                        <strong style="font-size:13px; color:#14532d;">Una bidhaa nyingi?</strong>
                        <a href="/author/shops/template.xlsx" style="display:inline-block; margin-left:8px; background:#0f172a; color:#facc15; padding:7px 13px; border-radius:7px; text-decoration:none; font-weight:bold; font-size:12.5px;">⬇️ Pakua Fomu ya Excel (.xls)</a>
                    </div>
                        <form action="/author/shops/upload-file/{shop.id}" method="POST" enctype="multipart/form-data" style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:0;">
                        <input type="file" name="sheet_file" accept=".xls,.csv" required style="background:white; padding:6px; border:1px solid #cbd5e1; border-radius:6px; font-size:12.5px;">
                        <button type="submit" style="background:#16a34a; color:white; border:none; padding:9px 15px; border-radius:7px; font-weight:bold; cursor:pointer; font-size:12.5px;">⬆️ Pakia Fomu Iliyojazwa</button>
                        </form>
                 </div>
                    
                <div style="overflow-x:auto;">
                    <table id="standardProductGrid" style="width:100%; border-collapse:collapse; min-width:740px;">
                        <thead>
                            <tr style="background:#14532d; color:white; font-size:12.5px; text-align:left;">
                                <th style="padding:9px;">SKU (Hiari)</th>
                                <th style="padding:9px;">Jina la Bidhaa *</th>
                                <th style="padding:9px;">Kundi / Aina</th>
                                <th style="padding:9px;">Kipimo</th>
                                <th style="padding:9px;">Rangi (Tenganisha kwa koma)</th>
                                <th style="padding:9px;">Bei (TZS) *</th>
                                <th style="padding:9px;">Idadi (Stock) *</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="SM-021" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Mfano: T-Shirt ya Polo" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Nguo" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" value="Pcs" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Nyekundu, Nyeusi" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="number" placeholder="15000" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="number" value="20" style="width:94%; border:none; padding:6px; outline:none;"></td>
                            </tr>
                            <tr>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="SM-022" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Mfano: Soda Chungwa 500ml" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Vinywaji" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" value="Chupa" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" value="Standard" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="number" placeholder="1000" style="width:94%; border:none; padding:6px; outline:none;"></td>
                                <td style="border:1px solid #cbd5e1; padding:4px;"><input type="number" value="50" style="width:94%; border:none; padding:6px; outline:none;"></td>
                            </tr>
                        </tbody>
                    </table>
                </div>

                <div style="margin-top:14px; display:flex; gap:10px; flex-wrap:wrap;">
                    <button type="button" onclick="addStandardRow()" style="background:white; border:1.5px solid #16a34a; color:#16a34a; padding:10px 16px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:13.5px;">
                        + Ongeza Mstari Mwingine
                    </button>
                    <button type="button" onclick="submitStandardGrid()" style="background:#16a34a; color:white; border:none; padding:10px 20px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:13.5px;">
                        💾 Hifadhi &amp; Endelea Kupakia Picha ➔
                    </button>
                </div>
            </div>

            <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); border-top:4px solid #2563eb;">
                <h3 style="margin:0 0 6px; color:#1e3a8a;">📷 Hatua ya 2: Pakia Picha kwa Kila Bidhaa na Rangi</h3>
                <p style="font-size:13px; color:#475569; margin:0 0 16px;">
                    Bonyeza kitufe cha kamera mbele ya kila bidhaa/rangi kupiga picha au kuchagua kutoka kwenye simu/kompyuta yako — picha inajihifadhi papo hapo:
                </p>
                <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(210px, 1fr)); gap:14px;">
                    {media_cards or '<p style="grid-column:1/-1; text-align:center; color:#64748b; padding:20px;">Jaza angalau bidhaa moja kwenye Hatua ya 1 hapo juu, kisha kadi za kupakia picha zitatokea hapa.</p>'}
                </div>
            </div>
        </div>

        <script>
        const CURRENT_SHOP_ID = {shop.id};

        function addStandardRow() {{
            const tbody = document.querySelector("#standardProductGrid tbody");
            const tr = document.createElement("tr");
            tr.innerHTML =
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="SKU" style="width:94%; border:none; padding:6px; outline:none;"></td>' +
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Jina la Bidhaa" style="width:94%; border:none; padding:6px; outline:none;"></td>' +
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" placeholder="Kundi" style="width:94%; border:none; padding:6px; outline:none;"></td>' +
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" value="Pcs" style="width:94%; border:none; padding:6px; outline:none;"></td>' +
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="text" value="Standard" style="width:94%; border:none; padding:6px; outline:none;"></td>' +
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="number" placeholder="Bei" style="width:94%; border:none; padding:6px; outline:none;"></td>' +
                '<td style="border:1px solid #cbd5e1; padding:4px;"><input type="number" value="20" style="width:94%; border:none; padding:6px; outline:none;"></td>';
            tbody.appendChild(tr);
        }}

        async function submitStandardGrid() {{
            const rows = document.querySelectorAll("#standardProductGrid tbody tr");
            const items = [];
            rows.forEach(tr => {{
                const inps = tr.querySelectorAll("input");
                if (inps[1].value.trim() && inps[5].value) {{
                    items.push({{
                        sku: inps[0].value.trim(),
                        name: inps[1].value.trim(),
                        category: inps[2].value.trim() || "General",
                        unit: inps[3].value.trim() || "Pcs",
                        colors: inps[4].value.trim() || "Standard",
                        price: parseFloat(inps[5].value),
                        stock: parseInt(inps[6].value || "20", 10)
                    }});
                }}
            }});
            if (!items.length) {{
                alert("Tafadhali jaza angalau bidhaa moja yenye Jina la Bidhaa na Bei.");
                return;
            }}
            const res = await fetch("/author/shops/save-grid/" + CURRENT_SHOP_ID, {{
                method: "POST",
                headers: {{"Content-Type": "application/json"}},
                body: JSON.stringify({{items: items}})
            }});
            const data = await res.json();
            if (data.ok) {{
                window.location.href = "/author/shops/manage/" + CURRENT_SHOP_ID + "?msg=" + encodeURIComponent("Bidhaa/Rangi " + data.created + " zimehifadhiwa! Sasa pakia picha zake hapa chini.");
            }} else {{
                alert(data.error || "Hitilafu imetokea.");
            }}
        }}

        function compressImageFile(file) {{
            return new Promise((resolve) => {{
                const reader = new FileReader();
                reader.onload = function(e) {{
                    const img = new Image();
                    img.onload = function() {{
                        const canvas = document.createElement("canvas");
                        const maxDim = 800;
                        let w = img.width, h = img.height;
                        if (w > maxDim || h > maxDim) {{
                            if (w > h) {{ h = Math.round(h * maxDim / w); w = maxDim; }}
                            else {{ w = Math.round(w * maxDim / h); h = maxDim; }}
                        }}
                        canvas.width = w;
                        canvas.height = h;
                        const ctx = canvas.getContext("2d");
                        ctx.fillStyle = "#ffffff";
                        ctx.fillRect(0, 0, w, h);
                        ctx.drawImage(img, 0, 0, w, h);
                        canvas.toBlob((blob) => {{
                           resolve(blob ? new File([blob], file.name.replace(/[.][^.]+$/, ".jpg"), {{type: "image/jpeg"}}) : file);
                        }}, "image/jpeg", 0.82);
                    }};
                    img.onerror = () => resolve(file);
                    img.src = e.target.result;
                }};
                reader.onerror = () => resolve(file);
                reader.readAsDataURL(file);
            }});
        }}

        async function uploadShopItemPhoto(itemId, input) {{
            if (!input.files || !input.files.length) return;
            const box = document.getElementById("preview-" + itemId);
            box.innerHTML = "<span style='font-size:13px; color:#16a34a;'>⏳ Inapakia picha...</span>";

            const smallFile = await compressImageFile(input.files[0]);
            const fd = new FormData();
            fd.append("item_photo", smallFile);

            const res = await fetch("/author/shops/item-photo-ajax/" + itemId, {{
                method: "POST",
                body: fd
            }});
            const data = await res.json();
            if (data.ok && data.image_url) {{
                box.innerHTML = '<img src="' + data.image_url + '" style="width:100%; height:100%; object-fit:contain;">';
            }} else {{
                box.innerHTML = "<span style='font-size:12px; color:#dc2626;'>Imeshindwa, jaribu tena</span>";
            }}
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """

@app.get("/author/shops/edit/{product_id}", response_class=HTMLResponse)
def author_edit_shop_page(request: Request, product_id: int, msg: str = "", err: str = ""):
    nav_html = get_navbar(request) if "get_navbar" in globals() and callable(get_navbar) else ""
    footer_html = globals().get("FOOTER", "")
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        shop = session.get(Product, product_id)
        if not author or not shop or shop.author_id != author.id or getattr(shop, "category", None) != "Shop":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        gallery_urls = _parse_shop_gallery(shop)
        current_status = getattr(shop, "status", None) or "Draft"

        title_val = (getattr(shop, "title", None) or "").strip().replace('"', "&quot;")
        loc_raw = f"{getattr(shop, 'region', '') or ''} - {getattr(shop, 'district', '') or ''}".strip(" -")
        location_val = loc_raw.replace('"', "&quot;")
        raw_phone = (
            getattr(shop, "payout_account", None)
            or getattr(shop, "contact_phone", None)
            or getattr(author, "payout_account", None)
            or getattr(author, "phone_number", None)
            or ""
        )
        payment_phone_val = str(raw_phone).strip().replace('"', "&quot;")
        payout_name_val = str(getattr(shop, "payout_account_name", None) or getattr(author, "fullname", None) or "").strip().replace('"', "&quot;")
        payout_method_val = str(getattr(shop, "payout_method", None) or "Lipa Namba - M-Pesa").strip().replace('"', "&quot;")

        banner_html = ""
        if msg:
            banner_html = f'<div style="background:#dcfce7; color:#166534; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:bold;">✅ {msg}</div>'
        elif err:
            banner_html = f'<div style="background:#fee2e2; color:#991b1b; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-weight:bold;">⚠️ {err}</div>'

        thumbs_html = ""
        if gallery_urls:
            cards = []
            for idx, g_url in enumerate(gallery_urls):
                cards.append(
                    f'<div style="border:1px solid #e2e8f0; border-radius:8px; padding:6px; background:#f8fafc; width:110px; text-align:center;">'
                    f'<img src="{g_url}" style="width:100%; height:80px; object-fit:cover; border-radius:6px;">'
                    f'<div style="font-size:11px; color:#475569; margin-top:4px;">Picha #{idx + 1}</div>'
                    f'</div>'
                )
            thumbs_html = f'<div style="display:flex; gap:10px; flex-wrap:wrap; margin:10px 0 14px;">{"".join(cards)}</div>'

        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Edit Duka — {title_val or 'Gophigo'}</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#1e293b;">
    {nav_html}
    <div style="max-width:720px; margin:28px auto; padding:0 15px;">
        <div style="background:white; padding:26px; border-radius:12px; box-shadow:0 4px 16px rgba(0,0,0,0.06);">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:16px;">
                <div>
                    <h2 style="margin:0; color:#0f172a;">✏️ Hariri Taarifa &amp; Picha za Duka</h2>
                    <p style="margin:4px 0 0; font-size:13px; color:#64748b;">Hali ya sasa: <strong>{current_status}</strong> — Endelea ulipoishia kabla ya kutuma kwa Admin.</p>
                </div>
                <a href="/author/shops" style="background:#e2e8f0; color:#0f172a; padding:8px 14px; border-radius:7px; text-decoration:none; font-weight:bold; font-size:13px;">⬅️ Rudi Orodha ya Maduka</a>
            </div>
            {banner_html}
            <form action="/author/shops/edit/{shop.id}" method="POST" enctype="multipart/form-data">
                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Jina la Duka / Supermarket *</label>
                <input type="text" name="title" value="{title_val}" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:14px; box-sizing:border-box;">

                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Eneo / Mahali (Mkoa - Wilaya, Mtaa) *</label>
                <input type="text" name="location" value="{location_val}" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:14px; box-sizing:border-box;">

                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Njia ya Malipo *</label>
                <input type="text" name="payout_method" value="{payout_method_val}" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:14px; box-sizing:border-box;">

                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Namba ya Malipo / Lipa Namba au Simu *</label>
                <input type="text" name="payment_phone" value="{payment_phone_val}" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:14px; box-sizing:border-box;">

                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Jina la Mpokeaji wa Malipo *</label>
                <input type="text" name="payout_account_name" value="{payout_name_val}" required style="width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:14px; box-sizing:border-box;">

                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Picha za Duka Zilizopo ({len(gallery_urls)} / 3+ zinapendekezwa)</label>
                {thumbs_html}

                <label style="display:block; font-weight:600; font-size:13px; margin-bottom:5px;">Ongeza / Badilisha Picha za Duka (Unaweza kuchagua picha 1 au zaidi)</label>
                <input type="file" name="shop_photos" accept="image/*" multiple style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:7px; margin-bottom:18px; background:#f8fafc; box-sizing:border-box;">

                <div style="display:flex; gap:10px; flex-wrap:wrap;">
                    <button type="submit" style="background:#2563eb; color:white; border:none; padding:12px 18px; border-radius:8px; font-weight:bold; cursor:pointer; font-size:13.5px;">💾 Hifadhi Mabadiliko ya Duka</button>
                    <a href="/author/shops/manage/{shop.id}" style="background:#0f172a; color:#facc15; padding:12px 18px; border-radius:8px; text-decoration:none; font-weight:bold; font-size:13.5px;">📦 Endelea Kwenye Bidhaa &amp; Picha ➔</a>
                </div>
            </form>
        </div>
    </div>
    {footer_html}
</body>
</html>"""
        return HTMLResponse(content=html, status_code=200)


@app.post("/author/shops/edit/{product_id}")
async def author_edit_shop_submit(
    request: Request,
    product_id: int,
    title: str = Form(...),
    location: str = Form(...),
    payout_method: str = Form("Lipa Namba - M-Pesa"),
    payment_phone: str = Form(...),
    payout_account_name: str = Form(""),
    shop_photos: list[UploadFile] = File(default=[]),
):
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    uploaded_urls = []
    for f in shop_photos or []:
        if f and f.filename:
            try:
                up = cloudinary.uploader.upload(f.file, folder="gophigo_shops", resource_type="image")
                if up.get("secure_url"):
                    uploaded_urls.append(up["secure_url"])
            except Exception as e:
                print("Shop edit photo upload error:", e)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        shop = session.get(Product, product_id)
        if not author or not shop or shop.author_id != author.id or getattr(shop, "category", None) != "Shop":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        shop.title = title.strip()
        if " - " in location:
            reg_part, dist_part = location.split(" - ", 1)
            shop.region = reg_part.strip()
            shop.district = dist_part.strip()
        else:
            shop.district = location.strip()

        shop.payout_method = payout_method.strip()
        shop.payout_account = payment_phone.strip() 
        if payout_account_name.strip():
            shop.payout_account_name = payout_account_name.strip().title()

        if uploaded_urls:
            existing_list = _parse_shop_gallery(shop)
            for u in uploaded_urls:
                if u not in existing_list:
                    existing_list.append(u)
            shop.gallery_images = json.dumps(existing_list)
            if not getattr(shop, "cover_image", None):
                shop.cover_image = uploaded_urls[0]

        session.add(shop)
        session.commit() 

    return RedirectResponse(
        url=f"/author/shops/edit/{product_id}?msg={quote('Taarifa za duka zimehifadhiwa! Unaweza kuendelea na bidhaa au kutuma kwa Admin.')}",
        status_code=303,
    )


def _parse_shop_gallery(shop) -> list[str]:
    raw_gallery = (getattr(shop, "gallery_images", None) or "").strip()
    urls: list[str] = []
    if raw_gallery.startswith("["):
        try:
            parsed = json.loads(raw_gallery)
            if isinstance(parsed, list):
                urls = [str(u).strip() for u in parsed if str(u).strip()]
        except Exception:
            urls = []
    elif raw_gallery:
        urls = [u.strip() for u in raw_gallery.split(",") if u.strip()]

    cover = (getattr(shop, "cover_image", None) or "").strip()
    if cover and cover not in urls:
        urls.insert(0, cover)
    return urls


@app.post("/author/shops/submit/{product_id}")
def author_submit_shop_for_review(request: Request, product_id: int):
    from urllib.parse import quote

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    try:
        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            shop = session.get(Product, product_id)
            if not author or not shop or shop.author_id != author.id or getattr(shop, "category", None) != "Shop":
                return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

            items_count = len(session.exec(select(ShopItem).where(ShopItem.product_id == shop.id)).all())
            total_shop_photos = len(_parse_shop_gallery(shop))

            if total_shop_photos < 3:
                return RedirectResponse(
                    url=f"/author/shops/edit/{product_id}?err={quote('Weka picha angalau 3 za duka kabla ya kutuma kwa Admin.')}",
                    status_code=303,
                )
            if items_count < 1:
                return RedirectResponse(
                    url=f"/author/shops/manage/{product_id}?err={quote('Ongeza angalau bidhaa 1 kabla ya kutuma duka kwa Admin.')}",
                    status_code=303,
                )

            shop.status = "Pending Review"
            session.add(shop)
            session.commit()

        return RedirectResponse(
            url=f"/author/shops?msg={quote('Duka limetumwa rasmi kwa Admin kwa ajili ya uhakiki!')}",
            status_code=303,
        )
    except Exception as exc:
        return HTMLResponse(
            f"<div style='max-width:650px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu Wakati wa Kutuma Kwa Admin:</h3><pre>{exc}</pre></div>",
            status_code=500,
        )
        
@app.post("/author/shops/save-grid/{product_id}")
async def author_save_shop_editable_grid(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=401)

    payload = await request.json()
    rows = payload.get("items") or []
    created = 0
    min_price = None

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        shop = session.get(Product, product_id)
        if not author or not shop or shop.author_id != author.id:
            return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=403)

        for r in rows:
            name = str(r.get("name") or "").strip()
            if not name:
                continue
            try:
                p_val = float(r.get("price") or 0)
            except (TypeError, ValueError):
                continue
            if p_val <= 0:
                continue

            sku_val = str(r.get("sku") or "").strip() or None
            cat_val = str(r.get("category") or "General").strip() or "General"
            unit_val = str(r.get("unit") or "Pcs").strip() or "Pcs"
            stk_val = int(r.get("stock") or 20)
            colors_raw = str(r.get("colors") or "Standard").strip()
            color_list = [c.strip() for c in colors_raw.split(",") if c.strip()] or ["Standard"]

            for col_name in color_list:
                session.add(
                    ShopItem(
                        product_id=shop.id,
                        sku=sku_val,
                        item_name=name,
                        category_tag=cat_val,
                        unit=unit_val,
                        price=p_val,
                        variants=col_name,
                        stock_qty=max(1, stk_val),
                    )
                )
                created += 1
                if min_price is None or p_val < min_price:
                    min_price = p_val

        if min_price is not None and (min_price < float(shop.price or 0) or float(shop.price or 0) <= 1000):
            shop.price = min_price
            session.add(shop)
        session.commit()

    return JSONResponse({"ok": True, "created": created})


@app.post("/author/shops/upload-file/{product_id}")
async def author_upload_shop_csv_sheet(request: Request, product_id: int, sheet_file: UploadFile = File(...)):
    import csv
    import io
    from urllib.parse import quote
    import xml.etree.ElementTree as ET

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    raw_bytes = await sheet_file.read()
    text_data = raw_bytes.decode("utf-8-sig", errors="ignore").strip()
    rows_to_process = []

    if text_data.startswith("<?xml") or "<Workbook" in text_data[:400]:
        try:
            root = ET.fromstring(text_data)
            ns = {"ss": "urn:schemas-microsoft-com:office:spreadsheet"}
            for idx_r, row_el in enumerate(root.findall(".//ss:Worksheet/ss:Table/ss:Row", ns)):
                cells_vals = []
                for cell_el in row_el.findall("ss:Cell", ns):
                    data_el = cell_el.find("ss:Data", ns)
                    cells_vals.append((data_el.text or "").strip() if data_el is not None else "")
                if not any(cells_vals):
                    continue
                if idx_r == 0 and any(k in "".join(cells_vals).lower() for k in ("jina", "name", "price", "bei", "sku")):
                    continue
                rows_to_process.append(cells_vals)
        except Exception as xml_err:
            print("Excel XML parse error:", xml_err)

    if not rows_to_process:
        lines = [ln for ln in text_data.splitlines() if ln.strip()]
        if lines and lines[0].lower().startswith("sep="):
            lines = lines[1:]
        sample_block = "\n".join(lines[:5])
        delim = ";" if sample_block.count(";") > sample_block.count(",") else ","
        for idx_r, r in enumerate(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)):
            if idx_r == 0 and any(k in "".join(r).lower() for k in ("jina", "name", "price", "bei", "sku")):
                continue
            rows_to_process.append(r)

    created = 0
    min_price = None
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        shop = session.get(Product, product_id)
        if not author or not shop or shop.author_id != author.id:
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        for r in rows_to_process:
            if not r or len(r) < 6:
                continue
            sku_v = str(r[0] or "").strip() or None
            name_v = str(r[1] or "").strip()
            cat_v = str(r[2] or "General").strip() or "General"
            unit_v = str(r[3] or "Pcs").strip() or "Pcs"
            colors_v = str(r[4] or "Standard").strip()
            price_s = str(r[5] or "").replace(",", "").replace("TZS", "").replace("tzs", "").strip()
            stock_s = str(r[6] if len(r) > 6 else "20").replace(",", "").strip()

            if not name_v or not price_s:
                continue
            try:
                p_val = float(price_s)
                if p_val <= 0:
                    continue
                stk_val = int(float(stock_s)) if stock_s else 20
            except ValueError:
                continue

            color_list = [c.strip() for c in colors_v.split(",") if c.strip()] or ["Standard"]
            for col_name in color_list:
                session.add(
                    ShopItem(
                        product_id=shop.id,
                        sku=sku_v,
                        item_name=name_v,
                        category_tag=cat_v,
                        unit=unit_v,
                        price=p_val,
                        variants=col_name,
                        stock_qty=max(1, stk_val),
                    )
                )
                created += 1
                if min_price is None or p_val < min_price:
                    min_price = p_val

        if min_price is not None and (min_price < float(shop.price or 0) or float(shop.price or 0) <= 1000):
            shop.price = min_price
            session.add(shop)
        session.commit()

    return RedirectResponse(
        url=f"/author/shops/manage/{product_id}?msg={quote(f'Bidhaa/Rangi {created} zimepakiwa! Sasa pakia picha za kila bidhaa hapa chini.')}",
        status_code=303,
    )

@app.post("/author/shops/item-photo-ajax/{item_id}")
def author_upload_shop_item_photo_ajax(request: Request, item_id: int, item_photo: UploadFile = File(...)):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=401)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        it = session.get(ShopItem, item_id)
        if not author or not it:
            return JSONResponse({"ok": False, "error": "Not found"}, status_code=404)
        shop = session.get(Product, it.product_id)
        if not shop or shop.author_id != author.id:
            return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=403)

        up = cloudinary.uploader.upload(
            item_photo.file,
            folder="gophigo_shop_items",
            transformation=[
                {"width": 400, "height": 400, "crop": "pad", "background": "white"},
                {"quality": "auto", "fetch_format": "auto"},
            ],
            resource_type="image",
        )
        secure_url = up.get("secure_url")
        if secure_url:
            it.image_url = secure_url
            session.add(it)
            session.commit()
            return JSONResponse({"ok": True, "image_url": secure_url})

    return JSONResponse({"ok": False, "error": "Upload failed"}, status_code=500)

@app.post("/author/shops/delete-item/{item_id}")
def author_delete_shop_item(request: Request, item_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        it = session.get(ShopItem, item_id)
        if author and it:
            shop = session.get(Product, it.product_id)
            if shop and shop.author_id == author.id:
                pid = shop.id
                session.delete(it)
                session.commit()
                return RedirectResponse(url=f"/author/shops/manage/{pid}", status_code=303)
    return RedirectResponse(url="/author/shops", status_code=303)


@app.post("/author/shops/delete/{product_id}")
def author_delete_shop(request: Request, product_id: int):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        shop = session.get(Product, product_id)
        if author and shop and shop.author_id == author.id and shop.category == "Shop":
            for it in session.exec(select(ShopItem).where(ShopItem.product_id == shop.id)).all():
                session.delete(it)
            session.delete(shop)
            session.commit()
    return RedirectResponse(url="/author/shops", status_code=303)


@app.post("/author/shops/dispatch/{purchase_id}")
def dispatch_shop_shipment(
    request: Request,
    purchase_id: int,
    vehicle_type: str = Form("Bodaboda"),
    rider_name: str = Form(...),
    rider_phone: str = Form(...),
):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)
    with Session(engine) as session:
        p = session.get(Purchase, purchase_id)
        if p:
            session.execute(
                text("UPDATE purchase SET vehicle_type = :vt, rider_name = :rn, rider_phone = :rp, delivery_status = 'in_transit' WHERE id = :pid"),
                {"vt": vehicle_type, "rn": rider_name.strip(), "rp": rider_phone.strip(), "pid": p.id},
            )
            session.commit()
    return RedirectResponse(url="/author/shops", status_code=303)


# --- CUSTOMER: SHOP STOREFRONT & MULTI-ITEM CART (KM & REGIONAL KG SHIPPING) ---

@app.get("/shop/{product_id}", response_class=HTMLResponse)
def view_shop_storefront(request: Request, product_id: int, q: str = "", cat: str = ""):
    with Session(engine) as session:
        shop = session.get(Product, product_id)
        if not shop or shop.category != "Shop":
            return HTMLResponse(f"{get_navbar(request)}<h2 style='text-align:center; padding:50px;'>Duka halikupatikana.</h2>{FOOTER}", status_code=404)

        coords = session.execute(text("SELECT latitude, longitude, contact_phone FROM product WHERE id = :pid"), {"pid": shop.id}).first()
        s_lat = coords[0] if (coords and coords[0] is not None) else -6.8235
        s_lng = coords[1] if (coords and coords[1] is not None) else 39.2695
        s_phone = (coords[2] if (coords and coords[2]) else shop.payout_account) or ""

        pics = json.loads(shop.gallery_images or "[]") or ([shop.cover_image] if shop.cover_image else [])
        gallery_html = "".join([f'<img src="{u}" style="width:100%; height:175px; object-fit:cover; border-radius:10px;">' for u in pics[:4]])

        item_query = select(ShopItem).where(ShopItem.product_id == shop.id, ShopItem.is_available == True)
        if q:
            item_query = item_query.where(ShopItem.item_name.contains(q))
        if cat:
            item_query = item_query.where(ShopItem.category_tag == cat)
        items = session.exec(item_query).all()

        item_cards = ""
        for it in items:
            if it.image_url:
                media_block = f'''
                <div style="width:100%; height:145px; background:#ffffff; border:1px solid #e5e7eb; border-radius:8px; margin-bottom:8px; display:flex; align-items:center; justify-content:center; overflow:hidden;">
                    <img src="{it.image_url}" alt="{it.item_name}" loading="lazy" style="width:100%; height:100%; object-fit:contain;">
                </div>
                '''
            else:
                initials = "".join([w[0].upper() for w in it.item_name.split()[:2]]) or "GP"
                media_block = f'''
                <div style="width:100%; height:115px; border-radius:8px; margin-bottom:8px; background:linear-gradient(135deg, #ecfdf5, #d1fae5); border:1px dashed #6ee7b7; display:flex; flex-direction:column; align-items:center; justify-content:center; color:#065f46;">
                    <div style="font-size:24px; font-weight:900; letter-spacing:1px;">{initials}</div>
                    <div style="font-size:10.5px; font-weight:700; opacity:0.8;">{it.category_tag}</div>
                </div>
                '''
                
            variant_select = ""
            if it.variants:
                opts = "".join(f'<option value="{v.strip()}">{v.strip()}</option>' for v in it.variants.split("|") if v.strip())
                variant_select = f'<select name="var_{it.id}" style="padding:4px 6px; border:1px solid #cbd5e1; border-radius:5px; font-size:11.5px; margin-top:4px; width:100%;">{opts}</select>'

            cmp_html = f'<small style="text-decoration:line-through; color:#94a3b8; margin-left:5px;">TZS {it.compare_price:,.0f}</small>' if it.compare_price else ""
            item_cards += f"""
            <div style="background:white; border:1px solid #e2e8f0; border-radius:12px; padding:12px; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    {media_block}
                    <span style="background:#f1f5f9; color:#475569; padding:2px 7px; border-radius:4px; font-size:10.5px; font-weight:700;">{it.category_tag} • {it.weight_kg} kg</span>
                    <h4 style="margin:6px 0 4px; font-size:14.5px; color:#0f172a;">{it.item_name}</h4>
                    <div style="color:#16a34a; font-weight:900; font-size:14.5px;">TZS {it.price:,.0f}{cmp_html}</div>
                    {variant_select}
                </div>
                <div style="display:flex; align-items:center; justify-content:space-between; margin-top:10px; padding-top:8px; border-top:1px solid #f1f5f9;">
                    <button type="button" onclick="stepShopQty({it.id}, -1)" style="width:30px; height:30px; border-radius:6px; border:1px solid #cbd5e1; background:#f8fafc; font-weight:900; cursor:pointer;">−</button>
                    <input type="number" id="sqty_{it.id}" name="qty_{it.id}" class="shop-qty-inp" data-price="{float(it.price)}" data-weight="{float(it.weight_kg)}" data-name="{it.item_name}" value="0" min="0" max="{it.stock_qty}" onchange="recalcShopCart()" style="width:44px; text-align:center; border:1px solid #cbd5e1; border-radius:6px; padding:4px; font-weight:800;">
                    <button type="button" onclick="stepShopQty({it.id}, 1)" style="width:30px; height:30px; border-radius:6px; border:none; background:#16a34a; color:white; font-weight:900; cursor:pointer;">+</button>
                </div>
            </div>
            """

        dest_region_opts = "".join(
            f'<option value="{reg}" {"selected" if reg == (shop.region or "Dar es Salaam") else ""}>{reg}</option>'
            for reg in sorted(TZ_REGIONS_DISTRICTS.keys())
        )
        wa_digits = _normalize_tz_phone(s_phone)

    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{shop.title} — Nunua Bidhaa Online</title></head>
    <body style="font-family:Poppins, Arial, sans-serif; background:#f4f6f9; margin:0; color:#2c3e50;">
        {get_navbar(request)}
        <div style="max-width:980px; margin:25px auto; padding:0 15px;">
            <div style="background:white; padding:20px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06); margin-bottom:20px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <div>
                        <span style="background:#16a34a; color:white; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:bold;">🛒 SUPERMARKET &amp; STORE</span>
                        <h1 style="margin:8px 0 4px; font-size:24px;">{shop.title}</h1>
                        <p style="margin:0; color:#64748b; font-size:13.5px;">📍 {shop.district or ''}, {shop.region or ''}</p>
                    </div>
                    <div style="display:flex; gap:8px;">
                        <a href="tel:{s_phone}" style="background:#0f172a; color:white; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:bold;">📞 Piga Duka</a>
                        <a href="https://wa.me/{wa_digits}" target="_blank" style="background:#25D366; color:white; padding:8px 14px; border-radius:8px; text-decoration:none; font-size:13px; font-weight:bold;">💬 WhatsApp</a>
                    </div>
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-top:12px;">{gallery_html}</div>
            </div>

            <form method="GET" action="/shop/{shop.id}" style="display:flex; gap:8px; margin-bottom:16px; flex-wrap:wrap;">
                <input type="text" name="q" value="{q}" placeholder="Tafuta bidhaa dukani..." style="flex:1; min-width:200px; padding:10px; border:1px solid #cbd5e1; border-radius:8px;">
                <button type="submit" style="background:#0f172a; color:white; border:none; padding:10px 18px; border-radius:8px; font-weight:bold; cursor:pointer;">🔍 Tafuta</button>
            </form>

            <form action="/shop/{shop.id}/checkout" method="POST">
                <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:12px; margin-bottom:22px;">
                    {item_cards or '<p style="background:white; padding:20px; border-radius:10px; grid-column:1/-1;">Hakuna bidhaa zilizopatikana.</p>'}
                </div>

                <div style="background:white; padding:22px; border-radius:14px; box-shadow:0 2px 10px rgba(0,0,0,0.06);">
                    <h3 style="margin-top:0;">🚚 1. Chagua Njia ya Kupokea Mzigo</h3>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-bottom:16px;">
                        <label style="border:1.5px solid #16a34a; padding:11px; border-radius:8px; cursor:pointer; background:#f0fdf4;">
                            <input type="radio" name="shipping_mode" value="Local" checked onclick="setShipMode('Local')">
                            <strong>🛵 Ndani ya Mkoa (Km)</strong><br><small style="color:#64748b;">Bodaboda, Bajaji au Kirikuu</small>
                        </label>
                        <label style="border:1.5px solid #cbd5e1; padding:11px; border-radius:8px; cursor:pointer;">
                            <input type="radio" name="shipping_mode" value="Inter-Region" onclick="setShipMode('Inter-Region')">
                            <strong>🚌 Mikoani (Parcel / Kg)</strong><br><small style="color:#64748b;">Inapimwa kwa uzito (Kg) na mkoa</small>
                        </label>
                        <label style="border:1.5px solid #cbd5e1; padding:11px; border-radius:8px; cursor:pointer;">
                            <input type="radio" name="shipping_mode" value="Pickup" onclick="setShipMode('Pickup')">
                            <strong>🏪 Chukua Dukani (Bure)</strong><br><small style="color:#64748b;">Unapitia mwenyewe dukani</small>
                        </label>
                    </div>

                    <div id="localShipBox" style="background:#f8fafc; padding:14px; border-radius:10px; border:1px solid #e2e8f0; margin-bottom:14px;">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <strong style="font-size:13px;">Chagua Chombo &amp; Pima Umbali (Km):</strong>
                            <button type="button" onclick="measureShopDist()" style="background:#2563eb; color:white; border:none; padding:7px 12px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:12px;">📍 Pima GPS Yangu</button>
                        </div>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select id="shopVehicleSel" name="vehicle_type" onchange="recalcShopCart()" style="padding:10px; border:1px solid #cbd5e1; border-radius:6px;">
                                <option value="Bodaboda">🏍️ Bodaboda</option>
                                <option value="Bajaji">🛺 Bajaji</option>
                                <option value="Kirikuu / Van">🚐 Kirikuu / Van (Mzigo Mkubwa)</option>
                            </select>
                            <input type="text" name="delivery_address" placeholder="Mtaa / Nyumba / Eneo ulipo" style="padding:10px; border:1px solid #cbd5e1; border-radius:6px;">
                        </div>
                        <input type="hidden" name="distance_km" id="shopDistKm" value="2.0">
                    </div>

                    <div id="regionShipBox" style="display:none; background:#eff6ff; padding:14px; border-radius:10px; border:1px solid #bfdbfe; margin-bottom:14px;">
                        <strong style="font-size:13px; display:block; margin-bottom:8px;">🚌 Chagua Mkoa Unaoenda Mzigo:</strong>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:10px;">
                            <select id="destRegionSel" name="dest_region" onchange="recalcShopCart()" style="padding:10px; border:1px solid #cbd5e1; border-radius:6px;">{dest_region_opts}</select>
                            <input type="text" name="region_address" placeholder="Wilaya / Stendi ya Kupokelea Mzigo" style="padding:10px; border:1px solid #cbd5e1; border-radius:6px;">
                        </div>
                    </div>

                    <div style="background:#f0fdf4; border:2px solid #16a34a; padding:16px; border-radius:12px; margin-bottom:16px;">
                        <div style="font-size:12px; font-weight:800; color:#166534;">🛒 KIKAPU CHAKO (<span id="shopTotalKgTxt">0.0 kg</span>)</div>
                        <div id="shopCartSummary" style="font-size:13px; color:#334155; margin:6px 0;">Bado hujachagua bidhaa.</div>
                        <div style="display:flex; justify-content:space-between; font-size:13.5px; border-top:1px dashed #86efac; padding-top:8px;">
                            <span>Bidhaa: <strong id="shopSubTxt">TZS 0</strong></span>
                            <span>Usafiri: <strong id="shopShipTxt">TZS 2,500</strong></span>
                        </div>
                        <div style="font-size:20px; font-weight:900; color:#15803d; text-align:right; margin-top:6px;">JUMLA KUU: <span id="shopGrandTxt">TZS 2,500</span></div>
                    </div>

                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; margin-bottom:14px;">
                        <input type="text" name="customer_name" placeholder="Jina Lako Kamili" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
                        <input type="tel" name="phone_number" placeholder="Namba ya Simu ya Malipo (07...)" required style="padding:11px; border:1px solid #cbd5e1; border-radius:8px;">
                    </div>

                    <button type="submit" id="shopPayBtn" style="width:100%; background:#16a34a; color:white; border:none; padding:15px; border-radius:10px; font-weight:900; font-size:16px; cursor:pointer;">
                        📲 Lipia &amp; Weka Oda Sasa
                    </button>
                </div>
            </form>
        </div>

        <script>
        const SHOP_LAT = {s_lat};
        const SHOP_LNG = {s_lng};
        const ORIGIN_REG = "{shop.region or 'Dar es Salaam'}";
        let shipMode = 'Local';

        function stepShopQty(id, delta) {{
            const inp = document.getElementById('sqty_' + id);
            if (!inp) return;
            const cur = parseInt(inp.value || '0', 10);
            const mx = parseInt(inp.getAttribute('max') || '99', 10);
            inp.value = Math.max(0, Math.min(mx, cur + delta));
            recalcShopCart();
        }}

        function setShipMode(m) {{
            shipMode = m;
            document.getElementById('localShipBox').style.display = (m === 'Local') ? 'block' : 'none';
            document.getElementById('regionShipBox').style.display = (m === 'Inter-Region') ? 'block' : 'none';
            recalcShopCart();
        }}

        function recalcShopCart() {{
            let sub = 0, kg = 0, lines = [];
            document.querySelectorAll('.shop-qty-inp').forEach(inp => {{
                const q = parseInt(inp.value || '0', 10);
                if (q > 0) {{
                    const pr = parseFloat(inp.getAttribute('data-price') || '0');
                    const wt = parseFloat(inp.getAttribute('data-weight') || '0.5');
                    const nm = inp.getAttribute('data-name') || '';
                    sub += q * pr;
                    kg += q * wt;
                    lines.push('• <strong>' + nm + '</strong> x' + q + ' = TZS ' + (q * pr).toLocaleString());
                }}
            }});

            let ship = 0;
            if (shipMode === 'Local') {{
                const km = parseFloat(document.getElementById('shopDistKm').value || '2.0');
                const v = document.getElementById('shopVehicleSel').value;
                let base = 2500, perKm = 900;
                if (v === 'Bajaji') {{ base = 3500; perKm = 1300; }}
                if (v === 'Kirikuu / Van') {{ base = 12000; perKm = 2500; }}
                ship = Math.round((base + Math.max(0, km - 2.0) * perKm) / 500) * 500;
            }} else if (shipMode === 'Inter-Region') {{
                const dest = document.getElementById('destRegionSel').value;
                const same = (dest.toLowerCase() === ORIGIN_REG.toLowerCase());
                const base = same ? 7000 : 12000;
                const perKg = same ? 1500 : 2500;
                ship = Math.round((base + Math.max(0, Math.max(1, kg) - 2.0) * perKg) / 500) * 500;
            }}

            const grand = sub + ship;
            document.getElementById('shopTotalKgTxt').textContent = kg.toFixed(1) + ' kg';
            document.getElementById('shopCartSummary').innerHTML = lines.length ? lines.join('<br>') : 'Bado hujachagua bidhaa.';
            document.getElementById('shopSubTxt').textContent = 'TZS ' + sub.toLocaleString();
            document.getElementById('shopShipTxt').textContent = 'TZS ' + ship.toLocaleString();
            document.getElementById('shopGrandTxt').textContent = 'TZS ' + grand.toLocaleString();
            document.getElementById('shopPayBtn').textContent = '📲 Lipia & Weka Oda Sasa (TZS ' + grand.toLocaleString() + ')';
        }}

        function measureShopDist() {{
            if (!navigator.geolocation) return;
            navigator.geolocation.getCurrentPosition(pos => {{
                const R = 6371;
                const dLat = (pos.coords.latitude - SHOP_LAT) * Math.PI / 180;
                const dLon = (pos.coords.longitude - SHOP_LNG) * Math.PI / 180;
                const a = Math.sin(dLat/2)*Math.sin(dLat/2) + Math.cos(SHOP_LAT*Math.PI/180)*Math.cos(pos.coords.latitude*Math.PI/180)*Math.sin(dLon/2)*Math.sin(dLon/2);
                const km = Math.max(0.5, R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a)) * 1.25);
                document.getElementById('shopDistKm').value = km.toFixed(2);
                recalcShopCart();
            }});
        }}
        </script>
        {FOOTER}
    </body>
    </html>
    """


@app.post("/shop/{product_id}/checkout")
async def submit_shop_checkout(request: Request, product_id: int):
    import httpx

    try:
        form = await request.form()
        shipping_mode = str(form.get("shipping_mode") or "Local")
        vehicle_type = str(form.get("vehicle_type") or "Bodaboda")
        dest_region = str(form.get("dest_region") or "")
        addr = str(form.get("region_address") if shipping_mode == "Inter-Region" else form.get("delivery_address") or "").strip()
        dist_km = float(form.get("distance_km") or 2.0)
        customer_name = str(form.get("customer_name") or "Mteja").strip()
        phone_number = str(form.get("phone_number") or "").strip()

        with Session(engine) as session:
            shop = session.get(Product, product_id)
            if not shop:
                return RedirectResponse("/", status_code=303)

            items = session.exec(select(ShopItem).where(ShopItem.product_id == shop.id)).all()
            goods_total = 0.0
            total_kg = 0.0
            lines = []
            for it in items:
                raw_q = form.get(f"qty_{it.id}")
                q = int(raw_q) if (raw_q and str(raw_q).isdigit()) else 0
                if q > 0:
                    chosen_var = str(form.get(f"var_{it.id}") or "").strip()
                    label = f"{it.item_name} ({chosen_var})" if chosen_var else it.item_name
                    sub = q * float(it.price)
                    goods_total += sub
                    total_kg += q * float(it.weight_kg or 0.5)
                    lines.append(f"{label} x{q} (TZS {sub:,.0f})")

            if goods_total <= 0:
                return HTMLResponse("<script>alert('Chagua angalau bidhaa moja kwenye kikapu!'); window.history.back();</script>", status_code=400)

            ship_fee, ship_desc = _calc_shop_shipping_fee(
                shipping_mode, dist_km, vehicle_type, total_kg, dest_region or (shop.region or "Dar es Salaam"), shop.region or "Dar es Salaam"
            )

            goods_fee = round(goods_total * 0.10, 2)
            goods_partner = round(goods_total - goods_fee, 2)
            adv_25 = round(goods_partner * 0.25, 2)
            esc_75 = round(goods_partner - adv_25, 2)

            ship_gophigo = round(ship_fee * 0.10, 2)
            rider_90 = round(ship_fee - ship_gophigo, 2)

            total_fee = round(goods_fee + ship_gophigo, 2)
            grand_total = round(goods_total + ship_fee, 2)
            ref = f"SHOP-{uuid.uuid4().hex[:6].upper()}"
            otp = str(random.randint(1000, 9999))

            cust_email = get_signed_cookie(request, "customer_email")
            cust = session.exec(select(Customer).where(Customer.email == cust_email)).first() if cust_email else None
            if not cust:
                cust = session.exec(select(Customer)).first()
            if not cust:
                cust = Customer(
                    fullname=customer_name,
                    email=f"guest_{uuid.uuid4().hex[:6]}@gophigo.co.tz",
                    password="guest_checkout_only",
                )
                session.add(cust)
                session.commit()
                session.refresh(cust)

            p = Purchase(
                customer_id=cust.id,
                author_id=shop.author_id,
                book_title=f"{shop.title} ({ship_desc})",
                format_bought="Shop",
                phone_number=phone_number,
                amount_paid=grand_total,
                gophigo_fee=total_fee,
                partner_share=goods_partner,
                reference=ref,
                status="pending",
                region=dest_region or shop.region,
            )
            session.add(p)
            session.commit()
            session.refresh(p)
            purchase_id = int(p.id)

            # Hakikisha safu za usafiri zipo kabla ya ku-update
            for col_sql in (
                "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS shipping_zone VARCHAR DEFAULT 'Local';",
                "ALTER TABLE purchase ADD COLUMN IF NOT EXISTS total_weight_kg FLOAT DEFAULT 0.0;",
            ):
                try:
                    session.execute(text(col_sql))
                except Exception:
                    session.rollback()

            session.execute(
                text(
                    "UPDATE purchase SET product_id = :prod_id, fulfillment_type = :ft, vehicle_type = :vt, delivery_address = :da, "
                    "order_details = :od, delivery_otp = :otp, delivery_fare = :df, rider_share = :rs, "
                    "initial_partner_payout = :adv, escrow_held = :esc, shipping_zone = :sz, total_weight_kg = :wt WHERE id = :pid"
                ),
                {
                    "prod_id": shop.id,
                    "ft": shipping_mode,
                    "vt": ship_desc,
                    "da": f"{dest_region} - {addr}".strip(" -"),
                    "od": ", ".join(lines),
                    "otp": otp,
                    "df": ship_fee,
                    "rs": rider_90,
                    "adv": adv_25,
                    "esc": esc_75,
                    "sz": dest_region or "Local",
                    "wt": round(total_kg, 2),
                    "pid": purchase_id,
                },
            )
            session.commit()

            snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
            norm_phone = _normalize_tz_phone(phone_number)
            if snippe_key and norm_phone and len(norm_phone) == 12:
                name_parts = customer_name.split()
                first_n = name_parts[0] if name_parts else "Mteja"
                last_n = name_parts[-1] if len(name_parts) > 1 else "Gophigo"
                try:
                    httpx.post(
                        "https://api.snippe.sh/v1/payments",
                        json={
                            "payment_type": "mobile",
                            "details": {"amount": int(round(grand_total)), "currency": "TZS"},
                            "phone_number": norm_phone,
                            "customer": {
                                "firstname": first_n,
                                "lastname": last_n,
                                "email": "shop@gophigo.co.tz",
                            },
                            "webhook_url": "https://www.gophigo.co.tz/payments/webhook",
                            "metadata": {"purchase_reference": ref},
                        },
                        headers={"Authorization": f"Bearer {snippe_key}", "Content-Type": "application/json"},
                        timeout=15.0,
                    )
                except Exception as e:
                    print("Snippe Shop push error:", e)

        return RedirectResponse(url=f"/track/{ref}", status_code=303)
    except Exception as exc:
        return HTMLResponse(
            f"<div style='max-width:600px; margin:40px auto; background:#fee2e2; color:#991b1b; padding:20px; border-radius:10px;'><h3>Hitilafu ya Oda ya Duka:</h3><pre>{exc}</pre></div>",
            status_code=500,
        )

# --- ADMIN: APPROVE SUPERMARKETS & SHOPS ---

@app.get("/admin/shops", response_class=HTMLResponse)
def admin_manage_shops(request: Request, msg: str = "", err: str = ""):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)

    rows = ""
    with Session(engine) as session:
        shops = session.exec(
            select(Product)
            .where(Product.category == "Shop", Product.status != "Draft")
            .order_by(Product.id.desc())
        ).all()

        for s in shops:
            items = session.exec(select(ShopItem).where(ShopItem.product_id == s.id)).all()
            if not items:
                shop_fk = getattr(ShopItem, "shop_id", None)
                if shop_fk is not None:
                    items = session.exec(select(ShopItem).where(shop_fk == s.id)).all()

            raw_pics = getattr(s, "gallery_images", None) or "[]"
            try:
                pics = json.loads(raw_pics) if isinstance(raw_pics, str) else (raw_pics or [])
            except Exception:
                pics = []

            thumbs = "".join(
                f'<a href="{str(u).replace(chr(34), "&quot;")}" target="_blank">'
                f'<img src="{str(u).replace(chr(34), "&quot;")}" '
                f'style="width:48px; height:48px; object-fit:cover; border-radius:6px; border:1px solid #cbd5e1;"></a>'
                for u in pics
                if u
            )

            if items:
                item_lines = "".join(
                    f'<li style="margin-bottom:4px;">'
                    f'<strong>{str(getattr(it, "item_name", None) or getattr(it, "name", None) or "Bidhaa").replace("<", "&lt;").replace(">", "&gt;")}</strong>'
                    f' — Bei: <strong>TZS {float(getattr(it, "price", None) or 0):,.0f}</strong>'
                    f' | Stock: <strong>{int(getattr(it, "stock_qty", None) or getattr(it, "stock", None) or 0)}</strong>'
                    f'</li>'
                    for it in items
                )
                items_html = (
                    f'<details open style="margin-top:8px; background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; padding:8px 10px;">'
                    f'<summary style="cursor:pointer; font-size:12.5px; font-weight:700; color:#0f172a;">'
                    f'📦 Orodha ya Bidhaa ({len(items)})</summary>'
                    f'<ul style="margin:8px 0 0 18px; padding:0; font-size:12px; color:#334155;">{item_lines}</ul>'
                    f'</details>'
                )
            else:
                items_html = (
                    '<div style="margin-top:6px; font-size:12px; color:#b45309;">'
                    '⚠️ Hakuna bidhaa zilizoongezwa kwenye duka hili bado.</div>'
                )

            st_val = getattr(s, "status", None) or "Pending Review"
            st_color = (
                "#27ae60"
                if st_val == "Approved"
                else ("#e74c3c" if st_val == "Rejected" else "#f39c12")
            )

            payout_method = str(getattr(s, "payout_method", None) or "-").replace("<", "&lt;")
            payout_account = str(getattr(s, "payout_account", None) or "-").replace("<", "&lt;")
            region_txt = str(getattr(s, "region", None) or "").replace("<", "&lt;")
            district_txt = str(getattr(s, "district", None) or getattr(s, "location", None) or "").replace("<", "&lt;")
            title_txt = str(getattr(s, "title", None) or "Duka").replace("<", "&lt;")

            rows += f"""
            <tr>
                <td style="padding:10px; border-bottom:1px solid #eee; vertical-align:top;">
                    <strong>{title_txt}</strong> ({len(items)} bidhaa)<br>
                    <small style="color:#64748b;">💳 {payout_method}: {payout_account}</small>
                    <div style="display:flex; gap:5px; margin-top:5px; flex-wrap:wrap;">{thumbs}</div>
                    {items_html}
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee; vertical-align:top;">
                    {region_txt}<br><small style="color:#64748b;">{district_txt}</small>
                </td>
                <td style="padding:10px; border-bottom:1px solid #eee; vertical-align:top;">
                    <div style="color:{st_color}; font-weight:bold; margin-bottom:6px;">{st_val}</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <form method="post" action="/admin/shops/approve/{s.id}" style="margin:0;">
                            <button type="submit" style="background:#27ae60; color:#fff; border:none; padding:6px 10px; border-radius:5px; cursor:pointer; font-size:12px;">✓ Approve</button>
                        </form>
                        <form method="post" action="/admin/shops/reject/{s.id}" style="margin:0;">
                            <button type="submit" style="background:#e74c3c; color:#fff; border:none; padding:6px 10px; border-radius:5px; cursor:pointer; font-size:12px;">✕ Reject</button>
                        </form>
                    </div>
                </td>
            </tr>
            """

        if not rows:
            rows = """
            <tr>
                <td colspan="3" style="padding:16px; text-align:center; color:#64748b;">
                    Hakuna supermarkets au maduka yaliyotumwa kwa ukaguzi bado.
                </td>
            </tr>
            """

    banner = ""
    if msg:
        banner = f'<div style="background:#dcfce7; color:#166534; padding:10px 14px; border-radius:8px; margin-bottom:14px;">{msg.replace("<", "&lt;")}</div>'
    if err:
        banner = f'<div style="background:#fee2e2; color:#991b1b; padding:10px 14px; border-radius:8px; margin-bottom:14px;">{err.replace("<", "&lt;")}</div>'

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Simamia Supermarkets & Maduka</title>
    </head>
    <body style="font-family:system-ui,-apple-system,sans-serif; background:#f1f5f9; margin:0; padding:20px;">
        <div style="max-width:1050px; margin:0 auto; background:#fff; padding:22px; border-radius:12px; box-shadow:0 2px 10px rgba(0,0,0,.06);">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px; flex-wrap:wrap; gap:10px;">
                <h2 style="margin:0; color:#0f172a;">🛒 Simamia Supermarkets & Maduka</h2>
                <a href="/admin" style="text-decoration:none; background:#1e293b; color:#fff; padding:7px 12px; border-radius:6px; font-size:13px;">Admin Home</a>
            </div>
            {banner}
            <div style="overflow-x:auto;">
                <table style="width:100%; border-collapse:collapse;">
                    <thead>
                        <tr style="background:#f8fafc; text-align:left; border-bottom:2px solid #e2e8f0;">
                            <th style="padding:10px;">Duka, Bidhaa & Picha</th>
                            <th style="padding:10px;">Mahali</th>
                            <th style="padding:10px;">Hali & Hatua</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows}
                    </tbody>
                </table>
            </div>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html)                       
@app.post("/admin/shops/approve/{product_id}")
def admin_approve_shop(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        s = session.get(Product, product_id)
        if s:
            s.status = "Approved"
            session.add(s)
            session.commit()
    return RedirectResponse(url="/admin/shops", status_code=303)



@app.post("/admin/shops/reject/{product_id}")
def admin_reject_shop(request: Request, product_id: int):
    if not get_signed_cookie(request, "admin_session"):
        return RedirectResponse(url="/admin-login", status_code=303)
    with Session(engine) as session:
        s = session.get(Product, product_id)
        if s:
            s.status = "Rejected"
            session.add(s)
            session.commit()
    return RedirectResponse(url="/admin/shops", status_code=303)
app.include_router(creator_router)
app.include_router(storefront_router)

@app.get("/partner/menu", response_class=HTMLResponse)
def partner_services_menu_page(request: Request):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/partner/menu", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/partner/menu", status_code=303)

        author_name = (getattr(author, "fullname", None) or author.email or "Partner").replace("<", "&lt;").replace(">", "&gt;")

    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Menu Kuu ya Huduma — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
    {get_navbar(request)}
    <div style="max-width:920px; margin:28px auto; padding:0 15px;">
        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:20px;">
            <h2 style="margin:0 0 6px;">🧭 Menu Kuu ya Biashara &amp; Huduma</h2>
            <p style="margin:0; color:#64748b; font-size:13.5px;">Karibu <strong>{author_name}</strong> — chagua sehemu unayotaka kusimamia sasa:</p>
        </div>

        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(230px, 1fr)); gap:14px;">
            <a href="/author/shops" style="background:white; border:2px solid #16a34a; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🛒</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Supermarkets &amp; Maduka</strong>
                <small style="color:#64748b;">Simamia maduka, bidhaa, bei, stock na picha</small>
            </a>

            <a href="/author/stays" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🏨</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Hotels &amp; Apartments</strong>
                <small style="color:#64748b;">Sajili na simamia vyumba na malazi</small>
            </a>

            <a href="/author/restaurants" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🍽️</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Restaurants &amp; Delivery</strong>
                <small style="color:#64748b;">Menyu, oda za chakula na usafirishaji</small>
            </a>

            <a href="/author/halls" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🏛️</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Event Halls &amp; Walk-in</strong>
                <small style="color:#64748b;">Kumbi za sherehe/mikutano na kalenda</small>
            </a>

            <a href="/author/buses" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🚌</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Mabasi &amp; Seat Sync</strong>
                <small style="color:#64748b;">Ruti, tiketi na usawazishaji wa viti</small>
            </a>

            <a href="/author/fun" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🎡</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Fun, Pools &amp; Kids Park</strong>
                <small style="color:#64748b;">Tiketi za mabwawa na michezo</small>
            </a>

            <a href="/author/lipapolepole" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🎯</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">LipaPolepole Goals</strong>
                <small style="color:#64748b;">Matukio makubwa na mipango ya awamu</small>
            </a>

            <a href="/payouts" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">💰</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Wallet &amp; Mapato</strong>
                <small style="color:#64748b;">Angalia salio na malipo yako</small>
            </a>
        </div>
    </div>
    {FOOTER}
</body>
</html>"""
    return HTMLResponse(content=html, status_code=200)

@app.get("/author/menu", response_class=HTMLResponse)
def author_services_menu_page(request: Request, period: str = "month", service: str = "All"):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login?next=/author/menu", status_code=303)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        if not author:
            return RedirectResponse(url="/login?next=/author/menu", status_code=303)

        author_name = (getattr(author, "fullname", None) or author.email or "Partner").replace("<", "&lt;").replace(">", "&gt;")
        menu_report = build_service_sales_report(
            session=session,
            author_id=int(author.id),
            service_filter=service,
            period=period,
        )
        menu_report_html = render_sales_report_block(
            report=menu_report,
            base_url=f"/author/menu?service={service}",
            title=f"📊 Muhtasari wa Mauzo — {service}",
        )

    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Menu Kuu ya Huduma — Gophigo</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="font-family:'Poppins', Arial, sans-serif; background:#f4f6f9; margin:0; color:#0f172a;">
    {get_navbar(request)}
    <div style="max-width:920px; margin:28px auto; padding:0 15px;">
        <div style="background:white; padding:24px; border-radius:14px; box-shadow:0 4px 16px rgba(15,23,42,0.06); margin-bottom:20px;">
            <h2 style="margin:0 0 6px;">🧭 Menu Kuu ya Biashara &amp; Huduma</h2>
            <p style="margin:0; color:#64748b; font-size:13.5px;">Karibu <strong>{author_name}</strong> — chagua sehemu unayotaka kusimamia sasa:</p>
        </div>

        {menu_report_html}

        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(230px, 1fr)); gap:14px;">
            <a href="/author/shops" style="background:white; border:2px solid #16a34a; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🛒</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Supermarkets &amp; Maduka</strong>
                <small style="color:#64748b;">Simamia maduka, bidhaa, bei, stock na picha</small>
            </a>

            <a href="/author/stays" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🏨</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Hotels &amp; Apartments</strong>
                <small style="color:#64748b;">Sajili na simamia vyumba na malazi</small>
            </a>

            <a href="/author/restaurants" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🍽️</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Restaurants &amp; Delivery</strong>
                <small style="color:#64748b;">Menyu, oda za chakula na usafirishaji</small> 
            </a>

            <a href="/author/halls" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🏛️</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Event Halls &amp; Walk-in</strong>
                <small style="color:#64748b;">Kumbi za sherehe/mikutano na kalenda</small>
            </a>

            <a href="/author/buses" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🚌</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Mabasi &amp; Seat Sync</strong>
                <small style="color:#64748b;">Ruti, tiketi na usawazishaji wa viti</small>
            </a>

            <a href="/author/fun" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🎡</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Fun, Pools &amp; Kids Park</strong>
                <small style="color:#64748b;">Tiketi za mabwawa na michezo</small>
            </a>

            <a href="/author/lipapolepole" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">🎯</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">LipaPolepole Goals</strong>
                <small style="color:#64748b;">Matukio makubwa na mipango ya awamu</small>
            </a>

            <a href="/payouts" style="background:white; border:1px solid #cbd5e1; border-radius:12px; padding:18px; text-decoration:none; color:#0f172a; display:block;">
                <div style="font-size:22px;">💰</div>
                <strong style="display:block; font-size:16px; margin:6px 0 4px;">Wallet &amp; Mapato</strong>
                <small style="color:#64748b;">Angalia salio na malipo yako</small>
            </a>
        </div>
    </div>
    {FOOTER}
</body>
</html>"""
    return HTMLResponse(content=html, status_code=200)

@app.post("/author/orders/confirm-pin")
def author_confirm_delivery_pin(
    request: Request,
    reference: str = Form(...),
    otp_pin: str = Form(...),
    next_url: str = Form("/author/shops"),
):
    author_email = get_signed_cookie(request, "author_email")
    admin_sess = get_signed_cookie(request, "admin_session")
    if not author_email and not admin_sess:
        return RedirectResponse(url="/login", status_code=303)

    clean_ref = (reference or "").strip()
    clean_pin = (otp_pin or "").strip()
    safe_next = next_url if (next_url or "").startswith("/") else "/author/shops"

    with Session(engine) as session:
        p = session.exec(select(Purchase).where(Purchase.reference == clean_ref)).first()
        if not p:
            return HTMLResponse(
                "<script>alert('❌ Oda haikupatikana.'); window.history.back();</script>",
                status_code=404,
            )

        if author_email and not admin_sess:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author or p.author_id != author.id:
                return HTMLResponse("<h3>Unauthorized</h3>", status_code=403)

        row = session.execute(
            text("SELECT delivery_otp FROM purchase WHERE id = :pid"),
            {"pid": p.id},
        ).first()
        saved_otp = ((row[0] if row else "") or "").strip()

        if saved_otp and clean_pin == saved_otp:
            session.execute(
                text("UPDATE purchase SET delivery_status = 'delivered', escrow_held = 0 WHERE id = :pid"),
                {"pid": p.id},
            )
            p.status = "paid"
            session.add(p)
            session.commit()
            return RedirectResponse(url=safe_next, status_code=303)

    return HTMLResponse(
        "<script>alert('❌ PIN uliyoingiza si sahihi! Muulize mteja tarakimu 4 zilizo kwenye skrini yake.'); window.history.back();</script>",
        status_code=400,
    )
@app.get("/track/{reference}/status")
def check_track_payment_status(reference: str):
    import httpx

    with Session(engine) as session:
        p = session.exec(select(Purchase).where(Purchase.reference == reference)).first()
        if not p:
            return JSONResponse({"paid": False, "status": "not_found"}, status_code=404)

        st_now = str(getattr(p, "status", "") or "").strip().lower()
        snippe_key = os.getenv("SNIPPE_API_KEY", "").strip()
        snippe_tx_ref = str(getattr(p, "payout_ref", "") or "").strip()

        if st_now not in ("paid", "completed", "success", "succeeded") and snippe_key and snippe_tx_ref:
            try:
                r = httpx.get(
                    f"https://api.snippe.sh/v1/payments/{snippe_tx_ref}",
                    headers={"Authorization": f"Bearer {snippe_key}"},
                    timeout=10.0,
                )
                if r.status_code == 200:
                    body = r.json()
                    data = body.get("data") if isinstance(body.get("data"), dict) else body
                    remote_st = str(data.get("status") or "").strip().lower()
                    if remote_st in ("completed", "paid", "success", "succeeded"):
                        p.status = "paid"
                        session.add(p)
                        session.commit()
                        st_now = "paid"
            except Exception as e:
                print("Track status poll note:", e)

        extra = session.execute(
            text("SELECT delivery_otp FROM purchase WHERE id = :pid"),
            {"pid": p.id},
        ).first()
        otp_pin = (extra[0] if extra else "") or ""

        is_paid = st_now in ("paid", "completed", "success", "succeeded")
        return JSONResponse({
            "paid": is_paid,
            "status": st_now,
            "otp_pin": otp_pin if is_paid else "",
        })
@app.get("/author/hardware/template.xlsx")
def download_hardware_excel_template():
    xml_content = """<?xml version="1.0"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Worksheet ss:Name="Vifaa_Hardware">
  <Table>
   <Row>
    <Cell><Data ss:Type="String">SKU</Data></Cell>
    <Cell><Data ss:Type="String">Jina_la_Kifaa</Data></Cell>
    <Cell><Data ss:Type="String">Kipimo</Data></Cell>
    <Cell><Data ss:Type="String">Saizi_Rangi</Data></Cell>
    <Cell><Data ss:Type="String">Uzito_Kg</Data></Cell>
    <Cell><Data ss:Type="String">Bei_TZS</Data></Cell>
    <Cell><Data ss:Type="String">Idadi_Stock</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">HW-001</Data></Cell>
    <Cell><Data ss:Type="String">Saruji Twiga</Data></Cell>
    <Cell><Data ss:Type="String">Mfuko</Data></Cell>
    <Cell><Data ss:Type="String">42.5N</Data></Cell>
    <Cell><Data ss:Type="Number">50.0</Data></Cell>
    <Cell><Data ss:Type="Number">18500</Data></Cell>
    <Cell><Data ss:Type="Number">100</Data></Cell>
   </Row>
   <Row>
    <Cell><Data ss:Type="String">HW-002</Data></Cell>
    <Cell><Data ss:Type="String">Nondo 12mm</Data></Cell>
    <Cell><Data ss:Type="String">Pcs</Data></Cell>
    <Cell><Data ss:Type="String">D12 x 12m</Data></Cell>
    <Cell><Data ss:Type="Number">10.5</Data></Cell>
    <Cell><Data ss:Type="Number">19500</Data></Cell>
    <Cell><Data ss:Type="Number">80</Data></Cell>
   </Row>
  </Table>
 </Worksheet>
</Workbook>"""
    return Response(
        content=xml_content.strip(),
        media_type="application/vnd.ms-excel",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Hardware_Custom_Form.xls"},
    )

@app.get("/author/hardware/template.csv")
def download_hardware_csv_template():
    csv_content = (
        "SKU,Jina_la_Kifaa,Kipimo,Saizi_Rangi,Uzito_Kg,Bei_TZS,Idadi_Stock\n"
        "HW-001,Saruji Twiga,Mfuko,42.5N,50.0,18500,100\n"
        "HW-002,Nondo 12mm,Pcs,D12 x 12m,10.5,19500,80\n"
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=Gophigo_Hardware_Template.csv"},
    )


@app.post("/author/hardware/upload-file/{product_id}")
async def author_upload_hardware_csv(request: Request, product_id: int, sheet_file: UploadFile = File(...)):
    import csv
    import io
    from urllib.parse import quote
    import xml.etree.ElementTree as ET

    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return RedirectResponse(url="/login", status_code=303)

    raw_bytes = await sheet_file.read()
    text_data = raw_bytes.decode("utf-8-sig", errors="ignore").strip()
    rows_to_process = []

    if text_data.startswith("<?xml") or "<Workbook" in text_data[:400]:
        try:
            root = ET.fromstring(text_data)
            ns = {"ss": "urn:schemas-microsoft-com:office:spreadsheet"}
            for idx_r, row_el in enumerate(root.findall(".//ss:Worksheet/ss:Table/ss:Row", ns)):
                cells_vals = []
                for cell_el in row_el.findall("ss:Cell", ns):
                    data_el = cell_el.find("ss:Data", ns)
                    cells_vals.append((data_el.text or "").strip() if data_el is not None else "")
                if not any(cells_vals):
                    continue
                if idx_r == 0 and any(k in "".join(cells_vals).lower() for k in ("jina", "kifaa", "name", "bei", "price", "sku")):
                    continue
                rows_to_process.append(cells_vals)
        except Exception as xml_err:
            print("Hardware Excel XML parse error:", xml_err)

    if not rows_to_process:
        lines = [ln for ln in text_data.splitlines() if ln.strip()]
        if lines and lines[0].lower().startswith("sep="):
            lines = lines[1:]
        delim = ";" if ("\n".join(lines[:5])).count(";") > ("\n".join(lines[:5])).count(",") else ","
        for idx_r, r in enumerate(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)):
            if idx_r == 0 and any(k in "".join(r).lower() for k in ("jina", "kifaa", "name", "bei", "price", "sku")):
                continue
            rows_to_process.append(r)

    created = 0
    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        hw = session.get(Product, product_id)
        if not author or not hw or hw.author_id != author.id or hw.category != "Hardware":
            return HTMLResponse("<h1>Unauthorized</h1>", status_code=403)

        for r in rows_to_process:
            if not r or len(r) < 6:
                continue
            sku_v = str(r[0] or "").strip() or f"HW-{uuid.uuid4().hex[:5].upper()}"
            name_v = str(r[1] or "").strip()
            unit_v = str(r[2] or "Mfuko").strip() or "Mfuko"
            var_v = str(r[3] or "Standard").strip() or "Standard"
            wt_s = str(r[4] or "1.0").replace(",", "").strip()
            price_s = str(r[5] or "").replace(",", "").replace("TZS", "").replace("tzs", "").strip()
            stock_s = str(r[6] if len(r) > 6 else "20").replace(",", "").strip()

            if not name_v or not price_s:
                continue
            try:
                p_val = float(price_s)
                if p_val <= 0:
                    continue
                wt_val = max(0.1, float(wt_s or "1.0"))
                stk_val = max(1, int(float(stock_s or "20")))
            except ValueError:
                continue

            session.add(
                ShopItem(
                    product_id=hw.id,
                    sku=sku_v,
                    item_name=name_v,
                    category_tag="Hardware",
                    unit=unit_v,
                    price=p_val,
                    weight_kg=wt_val,
                    variants=var_v,
                    stock_qty=stk_val,
                    image_url=None,
                )
            )
            created += 1

        session.commit()

    return RedirectResponse(
        url=f"/author/hardware?msg={quote(f'Vifaa {created} vimepakiwa! Sasa pakia au piga picha moja moja kwa kila kifaa.')}",
        status_code=303,
    )

@app.post("/author/hardware/item-photo-ajax/{item_id}")
def author_upload_hardware_item_photo_ajax(request: Request, item_id: int, item_photo: UploadFile = File(...)):
    author_email = get_signed_cookie(request, "author_email")
    if not author_email:
        return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=401)

    with Session(engine) as session:
        author = session.exec(select(Author).where(Author.email == author_email)).first()
        it = session.get(ShopItem, item_id)
        if not author or not it:
            return JSONResponse({"ok": False, "error": "Not found"}, status_code=404)
        hw = session.get(Product, it.product_id)
        if not hw or hw.author_id != author.id or hw.category != "Hardware":
            return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=403)

        up = cloudinary.uploader.upload(
            item_photo.file,
            folder="gophigo_hardware_items",
            transformation=[
                {"width": 500, "height": 500, "crop": "pad", "background": "white"},
                {"quality": "auto", "fetch_format": "auto"},
            ],
            resource_type="image",
        )
        secure_url = up.get("secure_url")
        if secure_url:
            it.image_url = secure_url
            session.add(it)
            session.commit()
            return JSONResponse({"ok": True, "image_url": secure_url})

    return JSONResponse({"ok": False, "error": "Upload failed"}, status_code=500)
