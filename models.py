from datetime import datetime, timezone
from typing import Optional
from sqlmodel import SQLModel, Field 
class Author(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True) 
    fullname: str
    email: str  
    password: str 
    book_title: str
    slug: Optional[str] = Field(default=None, index=True)
    book_id: Optional[str] = Field(default=None, index=True, unique=True)
    ebook_price: float = Field(default=0.0)
    paperback_price: float = Field(default=0.0)
    book_format: str = Field(default="Ebook")
    membership_status: str = Field(default="Pending")
    book_status: str = Field(default="Pending Review")
    reset_token: Optional[str] = Field(default=None)
    cover_image: Optional[str] = Field(default=None)
    pdf_file: Optional[str] = Field(default=None)
    is_read: bool = Field(default=False)
    is_hidden: bool = Field(default=False)
    phone_number: Optional[str] = Field(default=None)
    author_reg_no: Optional[str] = Field(default=None, index=True, unique=True)
    nida_number: Optional[str] = Field(default=None)
    nida_doc_url: Optional[str] = Field(default=None)
    tin_number: Optional[str] = Field(default=None)
    tin_doc_url: Optional[str] = Field(default=None)
    kyc_status: str = Field(default="Pending Verification")
    payout_method: Optional[str] = Field(default="M-Pesa")        # M-Pesa, Mixx by Yas, Airtel Money, CRDB, NMB, NBC
    payout_account: Optional[str] = Field(default=None)           # Namba ya simu au akaunti ya benki
    payout_account_name: Optional[str] = Field(default=None)      # Jina la akaunti / laini
    account_type: Optional[str] = "individual"          # "individual" au "company"
    payout_bank_name: Optional[str] = None              # "NMB", "CRDB", "NBC", n.k.
    brella_number: Optional[str] = None
    brella_document_url: Optional[str] = None

class Product(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    author_id: int = Field(foreign_key="author.id")
    title: str
    category: str = Field(default="Book")  # Book, Newspaper, Manual, Ticket, Hotel, Apartment, Restaurant, Media, Law, Religious
    institution: Optional[str] = Field(default=None)
    course_code: Optional[str] = Field(default=None)
    price: float = Field(default=0.0)
    description: Optional[str] = Field(default=None)
    cover_image: Optional[str] = Field(default=None)
    gallery_images: Optional[str] = Field(default="[]")  # JSON list ya URLs za picha zote (angalau 3)
    file_url: Optional[str] = Field(default=None)
    product_code: Optional[str] = Field(default=None, index=True, unique=True)
    status: str = Field(default="Approved")
    is_hidden: bool = Field(default=False)
    religion: Optional[str] = Field(default=None)
    sub_category: Optional[str] = Field(default=None)
    year_of_study: Optional[str] = Field(default=None)
    language: Optional[str] = Field(default=None)
    media_type: Optional[str] = Field(default=None)
    trailer_url: Optional[str] = Field(default=None)
    duration: Optional[str] = Field(default=None)
    cast_or_artist: Optional[str] = Field(default=None)
    region: Optional[str] = Field(default=None)
    region_code: Optional[str] = Field(default="DAR")  # DAR, MWZ, ARU, ZNZ, KIG
    district: Optional[str] = Field(default=None)
    venue_type: Optional[str] = Field(default=None)
    address: Optional[str] = Field(default=None)
    ussd_short_name: Optional[str] = Field(default=None)
    payout_method: Optional[str] = Field(default="M-Pesa")        # M-Pesa, Mixx by Yas, Airtel Money, CRDB, NMB, NBC
    payout_account: Optional[str] = Field(default=None)           # Namba ya simu au akaunti ya benki
    payout_account_name: Optional[str] = Field(default=None)      # Jina la akaunti / laini


class HotelRoom(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id")
    room_type: str = Field(default="Normal")  # Hotel: Standard, Deluxe, Suite | Apartment: 1-Bedroom, 2-Bedroom
    rate_per_night: float = Field(default=0.0)
    total_rooms: int = Field(default=1)
    available_rooms: int = Field(default=1)
    amenities: Optional[str] = Field(default=None)
    commission_percent: float = Field(default=12.0)
    is_active: bool = Field(default=True)


class Customer(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    fullname: str
    email: str
    password: str
    reset_token: Optional[str] = Field(default=None)
    avatar_url: Optional[str] = None


class Purchase(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    customer_id: int
    author_id: int
    book_title: str
    pdf_file: Optional[str] = Field(default=None)
    format_bought: str = Field(default="Ebook")  # "Ebook", "Paperback", "Hotel", "Apartment", "Restaurant", "BusTicket"
    phone_number: Optional[str] = Field(default=None)
    region: Optional[str] = Field(default=None)
    shipping_address: Optional[str] = Field(default=None)
    reference: Optional[str] = Field(default=None, index=True)
    snippe_ref: Optional[str] = Field(default=None)
    scanned: bool = Field(default=False)
    status: str = Field(default="pending")  # pending | partially_paid | paid | cancelled_expired | awaiting_seat
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    amount_paid: Optional[float] = Field(default=0.0)
    supporter_tier: Optional[str] = Field(default="Standard")
    referrer_id: Optional[int] = Field(default=None)
    referral_commission: float = Field(default=0.0)
    room_id: Optional[int] = Field(default=None)
    check_in_date: Optional[str] = Field(default=None)
    check_out_date: Optional[str] = Field(default=None)
    nights: int = Field(default=1)
    rooms_booked: int = Field(default=1)
    gophigo_fee: float = 0.0
    partner_share: float = 0.0
    initial_partner_payout: float = Field(default=0.0)  # 25% ya kianzio inayokwenda moja kwa moja kwa mshirika
    escrow_held: float = Field(default=0.0)             # 75% ya kianzio inayoshikiliwa GOPHIGO
    payout_status: str = "pending"
    payout_ref: Optional[str] = None

    # --- Bus Ticketing & LipaPolepole Fields ---
    bus_route_id: Optional[int] = Field(default=None, index=True)
    passenger_name: Optional[str] = Field(default=None)
    travel_date: Optional[str] = Field(default=None)              # "YYYY-MM-DD"
    departure_datetime: Optional[datetime] = Field(default=None)  # Exact departure timestamp (UTC)
    seat_number: Optional[str] = Field(default=None)              # e.g. "1A"
    is_installment: bool = Field(default=False)
    total_price: float = Field(default=0.0)
    balance_due: float = Field(default=0.0)
    installment_deadline: Optional[datetime] = Field(default=None)
    reminder_sent: bool = Field(default=False)
    refund_amount: float = Field(default=0.0)


class Employee(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    fullname: str
    email: str
    password: str
    role: str
    must_change_password: bool = Field(default=True)
    reset_token: Optional[str] = Field(default=None)


class ProductTrack(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id")
    track_number: int = Field(default=1)
    track_title: str
    duration: Optional[str] = Field(default=None)
    file_url: str


class Review(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    author_id: int
    customer_id: int
    rating: int
    comment: str


class PayoutRequest(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    account_type: str = Field(default="author")  # "author" (creator 50%) or "customer" (affiliate 5%)
    account_id: int
    recipient_name: str
    phone_number: str
    network: str = Field(default="M-Pesa")  # M-Pesa, Mixx by Yas, Airtel Money, Halopesa
    amount: float
    status: str = Field(default="Pending")  # Pending, Paid, Rejected
    tx_reference: Optional[str] = Field(default=None)
    admin_note: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    processed_at: Optional[datetime] = Field(default=None)


class PromoCode(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    author_id: int = Field(foreign_key="author.id")
    product_id: Optional[int] = Field(default=None)  # None = valid across all creator's items
    code: str = Field(index=True, unique=True)
    discount_percent: float = Field(default=10.0)
    max_uses: int = Field(default=50)
    used_count: int = Field(default=0)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BusRoute(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    author_id: Optional[int] = Field(default=None, foreign_key="author.id")  # Partner account for payouts
    bus_company: str                      # e.g. "Abood Bus Service"
    ussd_short_name: Optional[str] = None # Max 14 chars for USSD, e.g. "Abood Bus"
    origin: str                           # e.g. "Dar es Salaam"
    origin_code: str = Field(default="DAR")       # 3-letter USSD code: DAR, KIG, MWZ, ARU, DOD
    destination: str                      # e.g. "Kigoma"
    destination_code: str = Field(default="KIG")  # 3-letter USSD code
    fare: float                           # e.g. 50000.0
    departure_time: Optional[str] = "06:00 AM"
    inventory_mode: str = Field(default="DEDICATED_BLOCK")  # DEDICATED_BLOCK | DISPATCH_CONFIRM | LIVE_API
    dedicated_seats: Optional[str] = Field(default="1A,1B,2A,2B,3A,3B")  # Seats exclusively held for GOPHIGO
    commission_percent: float = Field(default=10.0)
    is_active: bool = True


class CustomerWallet(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    customer_id: int = Field(index=True, unique=True)
    phone_number: Optional[str] = Field(default=None, index=True)
    balance: float = Field(default=0.0)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class USSDSession(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str = Field(index=True, unique=True)
    msisdn: str = Field(index=True)
    operator: Optional[str] = Field(default=None)
    current_step: str = Field(default="MAIN_MENU")
    state_json: str = Field(default="{}")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VipBid(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    reference: str = Field(index=True, unique=True)
    snippe_ref: Optional[str] = Field(default=None)
    item_id: Optional[int] = Field(default=None, index=True)
    item_title: str = Field(default="VIP Bid")
    bidder_name: str
    phone_number: str
    bid_amount: float = Field(default=0.0)
    status: str = Field(default="pending")  # pending | paid | outbid | won
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class RestaurantMenuItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(index=True)
    item_name: str
    category_tag: str = Field(default="Main Dish")
    price: float
    is_available: bool = Field(default=True)
    image_url: Optional[str] = Field(default=None)

class BusSeatHold(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(index=True)
    travel_date: str = Field(index=True)
    seat_number: str
    source: str = Field(default="walk_in")
    passenger_name: Optional[str] = Field(default=None)
    purchase_ref: Optional[str] = Field(default=None)


class AvailabilityBlock(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(index=True)
    room_id: Optional[int] = Field(default=None, index=True)
    start_date: str
    end_date: str
    units_blocked: int = Field(default=1)
    source: str = Field(default="walk_in")
    note: Optional[str] = Field(default=None)


class FunTicketTier(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(index=True)
    tier_name: str
    price: float
    is_active: bool = Field(default=True)
