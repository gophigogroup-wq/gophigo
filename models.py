from datetime import datetime, timezone
from typing import Optional
from sqlmodel import SQLModel, Field 
 

class HotelRoom(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id")
    room_type: str = Field(default="Normal")  # Suite, Executive, Normal, Restaurant Table/Package
    rate_per_night: float = Field(default=0.0)
    total_rooms: int = Field(default=1)
    available_rooms: int = Field(default=1)
    amenities: Optional[str] = Field(default=None)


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


class Product(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    author_id: int = Field(foreign_key="author.id")
    title: str
    category: str = Field(default="Book")  # Book, Newspaper, Manual, Ticket, Hotel, Media, Law, Religious
    institution: Optional[str] = Field(default=None)
    course_code: Optional[str] = Field(default=None)
    price: float = Field(default=0.0)
    description: Optional[str] = Field(default=None)
    cover_image: Optional[str] = Field(default=None)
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
    district: Optional[str] = Field(default=None)
    venue_type: Optional[str] = Field(default=None)
    address: Optional[str] = Field(default=None)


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
    format_bought: str = Field(default="Ebook")
    phone_number: Optional[str] = Field(default=None)
    region: Optional[str] = Field(default=None)
    shipping_address: Optional[str] = Field(default=None)
    reference: Optional[str] = Field(default=None, index=True)
    snippe_ref: Optional[str] = Field(default=None)
    scanned: bool = Field(default=False)
    status: str = Field(default="pending")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    amount_paid: Optional[float] = Field(default=None)
    supporter_tier: Optional[str] = Field(default="Standard")
    referrer_id: Optional[int] = Field(default=None)
    referral_commission: float = Field(default=0.0)
    room_id: Optional[int] = Field(default=None)
    check_in_date: Optional[str] = Field(default=None)
    nights: int = Field(default=1)
    rooms_booked: int = Field(default=1)
    gophigo_fee: float = 0.0
    partner_share: float = 0.0
    payout_status: str = "pending"
    payout_ref: Optional[str] = None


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
    bus_company: str  # e.g. "Abood Bus Service", "Musoma Express"
    origin: str       # e.g. "Kigoma", "Dar es Salaam"
    destination: str  # e.g. "Dar es Salaam", "Mwanza"
    fare: float       # e.g. 50000.0
    departure_time: Optional[str] = "06:00 AM"
    is_active: bool = True
