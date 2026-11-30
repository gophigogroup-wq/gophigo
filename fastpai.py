from fastapi import FastAPI, Form, Depends, HTTPException, status, Request, Response, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import SQLModel, Field, Session, create_engine, select
import hashlib, secrets, os, uuid, cloudinary, cloudinary.uploader, requests
import qrcode
import base64
from io import BytesIO
from datetime import datetime, timedelta, timezone
from security import hash_password, verify_and_upgrade_password, set_signed_cookie, get_signed_cookie
from database import engine, run_safe_schema_migrations
from models import HotelRoom, Author, Product, Customer, Purchase, Employee, ProductTrack, Review
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="templates")
import json
app = FastAPI()

from routers.auth import router as auth_router
from routers.payments import router as payments_router
from routers.admin import router as admin_router
from routers.hospitality import router as hospitality_router
from routers.creator import router as creator_router
app.include_router(creator_router)
app.include_router(hospitality_router)
app.include_router(auth_router)
app.include_router(payments_router)
app.include_router(admin_router)
cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET")
)

from database import engine, run_safe_schema_migrations
from models import HotelRoom, Author, Product, Customer, Purchase, Employee, ProductTrack, Review

run_safe_schema_migrations()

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

SQLModel.metadata.create_all(engine)

with Session(engine) as session:
    # Check if this is the first time we are migrating
    if not session.exec(select(Product)).first():
        authors = session.exec(select(Author)).all()
        for a in authors:
            new_product = Product(
                author_id=a.id,
                title=a.book_title,
                category="Book",
                price=a.ebook_price,
                cover_image=a.cover_image,
                file_url=a.pdf_file,
                product_code=a.book_id or f"GOP-2026-{a.id:04d}",
                status="Approved"
            )
            session.add(new_product)
        session.commit()
FOOTER = '<footer style="background-color: #2c3e50; color: white; text-align: center; padding: 20px; margin-top: 50px; font-family: Arial;"><p>&copy; 2026 Gophigo store. All rights reserved.</p></footer>'
PASSWORD_TOGGLE_SCRIPT = """
<script>
function togglePwd(inputId, btn) {
    var inp = document.getElementById(inputId);
    if (!inp) return;
    if (inp.type === "password") {
        inp.type = "text";
        btn.innerText = "🙈 Hide";
    } else {
        inp.type = "password";
        btn.innerText = "👁️ Show";
    }
}
</script>
"""

with Session(engine) as session:
    # Check if this is the first time we are migrating
    if not session.exec(select(Product)).first():
        authors = session.exec(select(Author)).all()
        for a in authors:
            # Migrate the old book into the new Product table
            new_product = Product(
                author_id=a.id,
                title=a.book_title,
                category="Book",
                price=a.ebook_price,
                cover_image=a.cover_image,
                file_url=a.pdf_file,
                product_code=a.book_id or f"GOP-2026-{a.id:04d}",
                status=a.book_status
            )
            session.add(new_product)
        session.commit()
         

def get_navbar(request: Request):
    a = get_signed_cookie(request, "author_email")
    c = get_signed_cookie(request, "customer_email")
    e = get_signed_cookie(request, "employee_email")
    ad = get_signed_cookie(request, "admin_session")
    links = ''
    
    if a:
        with Session(engine) as session:
            author = session.exec(select(Author).where(Author.email == a)).first()
            author_name = author.fullname if author else "Author"
            
        links += f'<a href="/author-dashboard" style="color: #f39c12; text-decoration: none; margin-left: 20px; font-weight: bold;">{author_name} Dashboard</a>'
        links += '<a href="/register" style="color: #3498db; text-decoration: none; margin-left: 20px; font-weight: bold;">Upload New Product</a>'
        links += '<a href="/author-reports" style="color: #9b59b6; text-decoration: none; margin-left: 20px; font-weight: bold;">Earnings Report</a>'
        links += '<a href="/logout" style="color: #e74c3c; text-decoration: none; margin-left: 20px;">Logout</a>'
    elif c:
        links += '<a href="/my-library" style="color: #2ecc71; text-decoration: none; margin-left: 20px; font-weight: bold;">My Library</a><a href="/customer-logout" style="color: #e74c3c; text-decoration: none; margin-left: 20px;">Logout</a>'
    elif e:
        links += '<a href="/employee-dashboard" style="color: #f39c12; text-decoration: none; margin-left: 20px; font-weight: bold;">Staff Dashboard</a><a href="/employee-logout" style="color: #e74c3c; text-decoration: none; margin-left: 20px;">Logout</a>'
    elif ad:
        links += '<a href="/admin" style="color: #e74c3c; text-decoration: none; margin-left: 20px; font-weight: bold;">Admin Dashboard</a><a href="/admin-logout" style="color: #e74c3c; text-decoration: none; margin-left: 20px;">Logout</a>'
    else:
        links += '<a href="/author-portal" style="color: white; text-decoration: none; margin-left: 20px;">Author Portal</a><a href="/customer-login" style="color: white; text-decoration: none; margin-left: 20px;">Customer Login</a><a href="/employee-login" style="color: #f39c12; text-decoration: none; margin-left: 20px; font-weight: bold;">Staff Login</a>'
        
    return f'<nav style="background-color: #2c3e50; padding: 15px 30px; display: flex; justify-content: space-between; align-items: center; font-family: Poppins, sans-serif;"><div style="font-size: 24px; font-weight: bold;"><a href="/" style="color: white; text-decoration: none;">🛍️ Gophigo Store</a></div><div>{links}</div></nav>'

@app.get("/", response_class=HTMLResponse)
def store(request: Request, search: str = None, category: str = "Book", region: str = None, district: str = None):
    regions_dict = globals().get("TZ_REGIONS_DISTRICTS", {})
    districts = regions_dict.get(region, []) if (region and region in regions_dict) else []
    cards = []

    with Session(engine) as session:
        query = select(Product).where(Product.status == "Approved", Product.is_hidden == False)
        query = query.where(Product.category == category)

        if search:
            query = query.where(Product.title.contains(search))
        if category == "Hotel":
            if region:
                query = query.where(Product.region == region)
            if district:
                query = query.where(Product.district == district)

        products = session.exec(query).all()

        for p in products:
            author = session.get(Author, p.author_id)
            author_name = p.cast_or_artist or (author.fullname if author else "Gophigo")

            reviews = session.exec(select(Review).where(Review.author_id == p.author_id)).all()
            avg = sum(r.rating for r in reviews) / len(reviews) if reviews else 0
            stars = "★" * int(round(avg)) if reviews else "New Release"

            if p.category == "Manual":
                extra_info = f"{p.institution or ''} | {p.course_code or ''}".strip(" |")
            elif p.category == "Law":
                extra_info = "Law & Manual"
            elif p.category == "Newspaper":
                extra_info = "News & Article"
            elif p.category == "Ticket":
                extra_info = "Event Ticket"
            elif p.category == "Hotel":
                extra_info = f"{p.district or ''}, {p.region or ''}".strip(", ")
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
            "regions": sorted(regions_dict.keys()),
            "districts": districts,
            "cards": cards,
        },
    )        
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

        supporters = []
        for vp in vip_purchases[-10:]:
            fan = session.get(Customer, vp.customer_id)
            supporters.append({
                "name": fan.fullname if fan else "VIP Fan",
                "icon": "👑" if vp.supporter_tier == "Executive Producer" else "⭐",
            })

        is_media_tiered = p.category == "Media" and base_price > 0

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
                "is_media_tiered": is_media_tiered,
                "supporters": supporters,
            },
        )

            
@app.post("/review/{purchase_id}")
def process_review(request: Request, purchase_id: int, rating: int = Form(...), comment: str = Form(...)):
    customer_email = get_signed_cookie(request, "customer_email")
    with Session(engine) as session:
        p = session.get(Purchase, purchase_id); c = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        session.add(Review(author_id=p.author_id, customer_id=c.id, rating=rating, comment=comment)); session.commit()
    return RedirectResponse(url="/my-library", status_code=303)
    
@app.post("/register", response_class=HTMLResponse)
def process_registration(
    request: Request,
    fullname: str = Form(None),
    email: str = Form(None),
    phone_number: str = Form(None),
    password: str = Form(None),
    nida_number: str = Form(None),
    tin_number: str = Form(None),
    nida_doc: UploadFile = File(None),
    tin_doc: UploadFile = File(None),
    book_title: str = Form(...),
    category: str = Form(...),
    institution: str = Form(None),
    course_code: str = Form(None),
    media_type: str = Form(None),
    cast_or_artist: str = Form(None),
    duration: str = Form(None),
    venue_type: str = Form(None),
    region: str = Form(None),
    district: str = Form(None),
    address: str = Form(None),
    price: float = Form(...),
    cover: UploadFile = File(...),
    pdf_file: UploadFile = File(None),
    trailer_file: UploadFile = File(None),
    agree_terms: str = Form(None)
):
    if not agree_terms:
        return HTMLResponse(content="<h1>Error</h1><p>You must agree to the Terms and Conditions and Owner Responsibility Declaration.</p>", status_code=400)

    author_email = get_signed_cookie(request, "author_email")
    current_year = datetime.now().year

    cover_url = cloudinary.uploader.upload(cover.file, folder="gophigo_covers", resource_type="image").get("secure_url")

    file_url = None
    if pdf_file and pdf_file.filename:
        if category == "Media":
            file_url = cloudinary.uploader.upload(pdf_file.file, folder="gophigo_media", resource_type="video").get("secure_url")
        else:
            file_url = cloudinary.uploader.upload(pdf_file.file, folder="gophigo_pdfs", resource_type="raw", access_mode="public").get("secure_url")

    trailer_url = None
    if trailer_file and trailer_file.filename:
        trailer_url = cloudinary.uploader.upload(trailer_file.file, folder="gophigo_trailers", resource_type="video").get("secure_url")

    with Session(engine) as session:
        total_products = len(session.exec(select(Product)).all())
        new_book_id = f"GOP-{current_year}-{total_products + 1:04d}"

        if author_email:
            author = session.exec(select(Author).where(Author.email == author_email)).first()
            if not author:
                return HTMLResponse(content="<h1>Error: Author session invalid. Please log in again.</h1>", status_code=400)
            reg_no_display = author.author_reg_no or f"GOP-AUTH-{current_year}-{author.id:04d}"
        else:
            if not phone_number or not nida_number or not (nida_doc and nida_doc.filename):
                return HTMLResponse(content="<h1>Error</h1><p>Phone number, NIDA number, and NIDA document are mandatory.</p>", status_code=400)

            existing = session.exec(select(Author).where(Author.email == email)).first()
            if existing:
                return HTMLResponse(content="<h1>Email already registered.</h1><a href='/login'>Login here</a>", status_code=400)

            nida_url = cloudinary.uploader.upload(nida_doc.file, folder="gophigo_kyc", resource_type="auto").get("secure_url")
            tin_url = cloudinary.uploader.upload(tin_doc.file, folder="gophigo_kyc", resource_type="auto").get("secure_url") if (tin_doc and tin_doc.filename) else None

            total_authors = len(session.exec(select(Author)).all())
            reg_no_display = f"GOP-AUTH-{current_year}-{total_authors + 1:04d}"

            author = Author(
                fullname=fullname,
                email=email,
                phone_number=phone_number.strip(),
                password=hashlib.sha256(password.encode()).hexdigest(),
                author_reg_no=reg_no_display,
                nida_number=nida_number.strip(),
                nida_doc_url=nida_url,
                tin_number=tin_number.strip() if tin_number else None,
                tin_doc_url=tin_url,
                kyc_status="Pending Verification",
                book_title=book_title,
                book_format=category,
                ebook_price=price,
                cover_image=cover_url,
                pdf_file=file_url,
                book_id=new_book_id,
                membership_status="Pending"
            )
            session.add(author)
            session.commit()
            session.refresh(author)
            author_email = email

        product_status = "Approved" if author.kyc_status == "Verified" else "Pending KYC"

        new_product = Product(
            author_id=author.id,
            title=book_title,
            category=category,
            institution=institution if institution else None,
            course_code=course_code if course_code else None,
            media_type=media_type if category == "Media" else None,
            cast_or_artist=cast_or_artist if category == "Media" else None,
            duration=duration if category == "Media" else None,
            trailer_url=trailer_url if category == "Media" else None,
            venue_type=venue_type if category == "Hotel" else None,
            region=region if category == "Hotel" else None,
            district=district if category == "Hotel" else None,
            address=address if category == "Hotel" else None,
            price=price,
            cover_image=cover_url,
            file_url=file_url,
            product_code=new_book_id,
            status=product_status
        )
        session.add(new_product)
        session.commit()

        success_html = f"""<html><body style="font-family:Arial; text-align:center; padding:60px 15px; background:#f4f4f4; margin:0;">
            {get_navbar(request)}
            <div style="text-align:center; padding:45px 30px; background:white; border-radius:10px; max-width:520px; margin:40px auto; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
                <h1 style="color:#2ecc71; margin-top:0;">Registration Complete!</h1>
                <p style="margin:8px 0;">Official Creator / Owner Registration Number:</p>
                <div style="background:#2c3e50; color:#f1c40f; font-size:22px; font-weight:bold; padding:10px 18px; border-radius:6px; display:inline-block; margin-bottom:15px;">{reg_no_display}</div>
                <p style="color:#e67e22; font-size:14px;"><strong>KYC Status:</strong> {author.kyc_status} (Your item <code>{new_product.title}</code> will go live automatically once KYC is verified.)</p>
                <br>
                <a href="/author-dashboard" style="background:#3498db; color:white; padding:12px 25px; text-decoration:none; border-radius:5px; font-weight:bold;">Go to My Dashboard</a>
            </div>
            {FOOTER}
        </body></html>"""

    response = HTMLResponse(content=success_html)
    response.set_cookie(key="author_email", value=author_email, httponly=True)
    return response        

@app.get("/customer-gateway", response_class=HTMLResponse)
def customer_gateway(request: Request, next: str = "/"):
    return f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="background:white; padding:40px; border-radius:8px; max-width:400px; margin:auto; text-align:center;"><h2>Before you buy...</h2><a href="/customer-login?next={next}" style="background:#3498db; color:white; padding:12px; text-decoration:none; border-radius:5px; display:block; margin-bottom:15px;">Login</a><a href="/customer-register?next={next}" style="background:#2ecc71; color:white; padding:12px; text-decoration:none; border-radius:5px; display:block;">Register</a></div></div>{FOOTER}</body></html>'
     
@app.get("/customer-logout")
def customer_logout():
    res = RedirectResponse(url="/", status_code=303); res.delete_cookie("customer_email"); return res

@app.get("/employee-login", response_class=HTMLResponse)
def employee_login_page(request: Request):
    return f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="background:white; padding:30px; border-radius:8px; max-width:400px; margin:auto;"><h2 style="color:#f39c12; text-align:center;">Staff Login</h2><form action="/employee-login" method="POST"><input type="email" name="email" required style="width:100%; padding:10px; margin:10px 0;" placeholder="Email"><input type="password" name="password" required style="width:100%; padding:10px; margin:10px 0;" placeholder="Password"><button type="submit" style="background:#f39c12; color:white; padding:12px; border:none; width:100%; border-radius:5px;">Login</button></form><p style="text-align:center; margin-top:15px;"><a href="/forgot-password" style="color:#e74c3c;">Forgot Password?</a></p><p style="text-align:center;"><a href="/admin-login">Admin Login</a></p></div></div>{FOOTER}</body></html>'

@app.post("/employee-login")
def process_employee_login(response: Response, email: str = Form(...), password: str = Form(...)):
    with Session(engine) as session:
        e = session.exec(select(Employee).where(Employee.email == email, Employee.password == hashlib.sha256(password.encode()).hexdigest())).first()
        if e:
            url = "/employee-change-password" if e.must_change_password else "/employee-dashboard"
            res = RedirectResponse(url=url, status_code=303); res.set_cookie(key="employee_email", value=e.email, httponly=True); return res
    return HTMLResponse(content=f"<h1>Login Failed. <a href='/employee-login'>Try again</a></h1>{FOOTER}", status_code=401)

@app.get("/employee-change-password", response_class=HTMLResponse)
def employee_change_password_page(request: Request):
    return f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="background:white; padding:30px; border-radius:8px; max-width:400px; margin:auto;"><h2 style="text-align:center; color:#e74c3c;">Change Password</h2><form action="/employee-change-password" method="POST"><input type="password" name="new_password" required style="width:100%; padding:10px; margin:10px 0;" placeholder="New Password"><button type="submit" style="background:#e74c3c; color:white; padding:12px; border:none; width:100%; border-radius:5px;">Update</button></form></div></div>{FOOTER}</body></html>'

@app.post("/employee-change-password")
def process_employee_change_password(request: Request, new_password: str = Form(...)):
    with Session(engine) as session:
        e = session.exec(select(Employee).where(Employee.email == get_signed_cookie("employee_email"))).first()
        e.password = hashlib.sha256(new_password.encode()).hexdigest(); e.must_change_password = False; session.add(e); session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)

@app.get("/employee-dashboard", response_class=HTMLResponse)
def employee_dashboard(request: Request):
    employee_email = get_signed_cookie("employee_email")
    if not employee_email: return RedirectResponse(url="/employee-login", status_code=303)
    with Session(engine) as session:
        e = session.exec(select(Employee).where(Employee.email == employee_email)).first()
        if e.must_change_password: return RedirectResponse(url="/employee-change-password", status_code=303)
        books = session.exec(select(Author).where(Author.book_status == ("Pending Review" if e.role == "Reviewer" else "Under Supervisor Review" if e.role == "Supervisor" else "Pending Final Approval"))).all()
        
        html = f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="display:flex; justify-content:space-between;"><h1>{e.role} Dashboard</h1><a href="/employee-logout" style="background:#e74c3c; color:white; padding:10px 20px; text-decoration:none; border-radius:5px; height:fit-content;">Sign Out</a></div><p>Welcome, <strong>{e.fullname}</strong>.</p><table border="1" style="width:100%; background:white; border-collapse:collapse;"><tr style="background:#f39c12; color:white;"><th>ID</th><th>Cover</th><th>Book</th><th>Status</th><th>Read</th><th>Action</th></tr>'
        
        for b in books:
            read_btn = f"<a href='/employee-read/{b.id}' style='background:#9b59b6; color:white; padding:5px 10px; text-decoration:none; border-radius:3px;'>📖 Read Book</a>"
            if not b.is_read:
                action_btn = "<span style='color:gray; font-style:italic;'>Must Read First</span>"
            else:
                if e.role == "Reviewer": action_btn = f"<a href='/employee-forward/{b.id}/Under Supervisor Review' style='background:#3498db; color:white; padding:5px 10px; text-decoration:none; border-radius:3px;'>Send to Supervisor</a>"
                elif e.role == "Supervisor": action_btn = f"<a href='/employee-forward/{b.id}/Pending Final Approval' style='background:#3498db; color:white; padding:5px 10px; text-decoration:none; border-radius:3px;'>Send to Approver</a>"
                elif e.role == "Approver": action_btn = f"<a href='/employee-approve/{b.id}' style='background:#2ecc71; color:white; padding:5px 10px; text-decoration:none; border-radius:3px;'>Approve</a> <a href='/employee-request-delete/{b.id}' style='background:#e74c3c; color:white; padding:5px 10px; text-decoration:none; border-radius:3px;'>Request Delete</a>"
            html += f"<tr><td>{b.id}</td><td><img src='{b.cover_image}' style='width:50px;'></td><td>{b.book_title}</td><td>{b.book_status}</td><td>{read_btn}</td><td>{action_btn}</td></tr>"
        return html + f"</table></div>{FOOTER}</body></html>"

@app.get("/employee-read/{author_id}", response_class=HTMLResponse)
def employee_read_book(request: Request, author_id: int):
    with Session(engine) as session:
        a = session.get(Author, author_id)
        a.is_read = True; session.add(a); session.commit()
        return f"<html><body style='margin:0; height:100vh; display:flex; flex-direction:column;'><div style='background:#1a252f; color:white; padding:15px; text-align:center; display:flex; justify-content:space-between;'><h3 style='margin:0;'>Staff Review - {a.book_title}</h3><a href='/employee-dashboard' style='color:#f39c12; text-decoration:none; font-weight:bold;'>← Back</a></div><iframe src='https://docs.google.com/viewer?url={a.pdf_file}&embedded=true' style='flex:1; border:none; width:100%; height:100vh;'></iframe></body></html>"

@app.get("/employee-forward/{author_id}/{new_status}")
def employee_forward(author_id: int, new_status: str):
    with Session(engine) as session:
        a = session.get(Author, author_id); a.book_status = new_status; a.is_read = False; session.add(a); session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)

@app.get("/employee-approve/{author_id}")
def employee_approve(author_id: int):
    with Session(engine) as session:
        a = session.get(Author, author_id); a.book_status = "Approved"; session.add(a); session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)

@app.get("/employee-request-delete/{author_id}")
def employee_request_delete(author_id: int):
    with Session(engine) as session:
        a = session.get(Author, author_id); a.book_status = "Pending Deletion"; session.add(a); session.commit()
    return RedirectResponse(url="/employee-dashboard", status_code=303)

@app.get("/employee-logout")
def employee_logout():
    res = RedirectResponse(url="/", status_code=303); res.delete_cookie("employee_email"); return res

@app.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    return f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="background:white; padding:30px; border-radius:8px; max-width:400px; margin:auto;"><h2 style="text-align:center;">Reset Password</h2><form action="/forgot-password" method="POST"><input type="email" name="email" required style="width:100%; padding:10px; margin:10px 0;" placeholder="Email"><button type="submit" style="background:#e74c3c; color:white; padding:12px; border:none; width:100%; border-radius:5px;">Generate Reset Link</button></form></div></div>{FOOTER}</body></html>'

@app.post("/forgot-password", response_class=HTMLResponse)
def process_forgot_password(request: Request, email: str = Form(...)):
    token = secrets.token_hex(16); found = False; link = ""
    with Session(engine) as session:
        a = session.exec(select(Author).where(Author.email == email)).first()
        if a: a.reset_token = token; session.add(a); session.commit(); found = True; link = f"/reset-password?token={token}&type=author"
        e = session.exec(select(Employee).where(Employee.email == email)).first()
        if e: e.reset_token = token; session.add(e); session.commit(); found = True; link = f"/reset-password?token={token}&type=employee"
        cust = session.exec(select(Customer).where(Customer.email == email)).first()
        if cust: 
            cust.reset_token = token
            session.add(cust)
            session.commit()
            found = True
            link = f"/reset-password?token={token}&type=customer"
    if found: return f"<html><body style='text-align:center; padding:50px;'>{get_navbar(request)}<h2 style='color:green;'>Simulated Email Sent</h2><a href='{link}' style='background:#3498db; color:white; padding:12px; text-decoration:none; border-radius:5px;'>Click to Reset</a>{FOOTER}</body></html>"
    return HTMLResponse(content=f"<h1>Email not found. <a href='/forgot-password'>Try again</a></h1>{FOOTER}", status_code=404)

@app.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request, token: str, type: str = "author"):
    return f'<html><body style="font-family:Arial; background:#f4f4f4;">{get_navbar(request)}<div style="padding:50px;"><div style="background:white; padding:30px; border-radius:8px; max-width:400px; margin:auto;"><h2>New Password</h2><form action="/reset-password" method="POST"><input type="hidden" name="token" value="{token}"><input type="hidden" name="type" value="{type}"><input type="password" name="new_password" required style="width:100%; padding:10px; margin:10px 0;"><button type="submit" style="background:#2ecc71; color:white; padding:12px; border:none; width:100%; border-radius:5px;">Update</button></form></div></div>{FOOTER}</body></html>'

@app.post("/reset-password", response_class=HTMLResponse)
def process_reset_password(request: Request, token: str = Form(...), new_password: str = Form(...), type: str = Form("author")):
    pwd = hashlib.sha256(new_password.encode()).hexdigest(); success = False
    with Session(engine) as session:
        if type == "author":
            a = session.exec(select(Author).where(Author.reset_token == token)).first()
            if a: a.password = pwd; a.reset_token = None; session.add(a); session.commit(); success = True
        elif type == "employee":
            e = session.exec(select(Employee).where(Employee.reset_token == token)).first()
            if e: e.password = pwd; e.must_change_password = False; e.reset_token = None; session.add(e); session.commit(); success = True
            elif type == "customer":
                c = session.exec(select(Customer).where(Customer.reset_token == token)).first()
                if c: 
                   c.password = pwd
                   c.reset_token = None
                   session.add(c)
                   session.commit()
                   success = True
    if success: return f"<html><body style='text-align:center; padding:50px;'><h1 style='color:green;'>Password Updated!</h1><a href='/login'>Login</a></body></html>"
    return HTMLResponse(content=f"<h1>Invalid token. <a href='/forgot-password'>Try again</a></h1>{FOOTER}", status_code=400)


@app.get("/terms", response_class=HTMLResponse)
def terms_page(request: Request):
    return '<html><body style="font-family:Arial; background:#f4f4f4; margin:0;">' + get_navbar(request) + f'<div style="padding: 50px; max-width: 800px; margin: auto; background: white; border-radius: 8px; margin-top: 40px; box-shadow: 0 4px 12px rgba(0,0,0,0.1);"><h1 style="color: #2c3e50; text-align: center;">Gophigo Author Terms & Conditions</h1><hr style="border: 1px solid #eee; margin: 20px 0;"><h3 style="color: #e74c3c;">1. Platform Role</h3><p>Gophigo store operates as a digital marketplace and distribution platform. Gophigo is not the publisher, creator, or owner of the books uploaded by authors.</p><h3 style="color: #e74c3c;">2. Author Responsibility</h3><p>By uploading a manuscript, the Author declares that they are the sole creator and copyright owner of the work, or have obtained all necessary legal rights and permissions to distribute the work.</p><h3 style="color: #e74c3c;">3. Prohibited Content</h3><p>Authors are strictly prohibited from uploading any material that is illegal, defamatory, infringing on copyright, plagiarized, or pornographic.</p><h3 style="color: #e74c3c;">4. Indemnification (Liability)</h3><p>The Author agrees to fully indemnify and hold harmless Gophigo store, its founders, and employees from any and all legal claims, damages, or expenses (including legal fees) arising from the Author\'s uploaded content. <strong>Gophigo will not be held responsible for any copyright disputes, legal actions, or damages resulting from the Author\'s actions.</strong> If a copyright claim is made against Gophigo due to an Author\'s book, Gophigo reserves the right to immediately remove the book and deduct any legal costs from the Author\'s pending royalties.</p><h3 style="color: #e74c3c;">5. Royalties and Fees</h3><p>Gophigo will retain a 50% commission on all net sales. The remaining 50% will be credited to the Author\'s dashboard. Gophigo reserves the right to adjust this fee structure with 30 days\' notice to the Author.</p><h3 style="color: #e74c3c;">6. Account Termination</h3><p>Gophigo reserves the right to suspend or permanently ban any Author and delete their books if they violate these terms, without refunding the annual membership fee.</p><h3 style="color: #e74c3c;">7. Governing Law</h3><p>These terms are governed by the laws of the United Republic of Tanzania.</p><br><p style="text-align: center; color: #7f8c8d; font-size: 14px;">Last updated: November 2026</p><div style="text-align: center; margin-top: 20px;"><a href="/register" style="background: #3498db; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">Back to Registration</a></div></div>' + FOOTER + '</body></html>'

@app.get("/book/{book_id}")
def direct_book_link(request: Request, book_id: str):
    with Session(engine) as session:
        product = session.exec(select(Product).where(Product.product_code == book_id)).first()
        
        if not product:
            return HTMLResponse(content="<h1>Book not found</h1>", status_code=404)
            
        # Check if they are logged in
        customer_email = get_signed_cookie(request, "customer_email")
        if not customer_email:
            # Send to login, but tell it to come BACK to this specific checkout page
            return RedirectResponse(url=f"/customer-login?next=/checkout-product/{product.id}", status_code=303)
            
        # If logged in, go straight to checkout
        return RedirectResponse(url=f"/checkout-product/{product.id}", status_code=303)
        

@app.get("/run-migration-v2")
def run_migration_v2():
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE product ADD COLUMN religion VARCHAR;"))
            conn.commit()
    except Exception:
        pass
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE product ADD COLUMN sub_category VARCHAR;"))
            conn.commit()
    except Exception:
        pass
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE product ADD COLUMN year_of_study VARCHAR;"))
            conn.commit()
    except Exception:
        pass
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE product ADD COLUMN language VARCHAR;"))
            conn.commit()
    except Exception:
        pass
        
    return {"status": "success", "message": "Product table updated with religion, sub_category, year_of_study, and language!"}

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
            elif product and product.category == "Media":
                kind = "Media"

            items.append({
                "purchase_id": p.id,
                "title": p.book_title,
                "cover": cover,
                "kind": kind,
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
@app.get("/item/{product_code}")
def direct_item_link(request: Request, product_code: str, ref: int = None):
    with Session(engine) as session:
        product = session.exec(select(Product).where(Product.product_code == product_code)).first()
        if not product:
            return HTMLResponse(content="<h1>Item not found</h1>", status_code=404)

        customer_email = get_signed_cookie(request, "customer_email")
        target = f"/checkout-product/{product.id}" if customer_email else f"/customer-login?next=/checkout-product/{product.id}"
        res = RedirectResponse(url=target, status_code=303)
        if ref:
            res.set_cookie(key="gophigo_ref", value=str(ref), max_age=86400 * 7)
        return res
        
@app.get("/scanner", response_class=HTMLResponse)
def scanner_page(request: Request):
    if not get_signed_cookie(request, "admin_session") and not get_signed_cookie("employee_email"):
        return RedirectResponse(url="/employee-login", status_code=303)

    return """
    <html><head>
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <script src="https://unpkg.com/html5-qrcode"></script>
    <style>
        body { font-family: Arial; text-align: center; background: #2c3e50; color: white; margin: 0; padding: 20px; }
        #reader { width: 100%; max-width: 400px; margin: auto; background: white; border-radius: 10px; padding: 10px; }
    </style>
    </head><body>
        <h1>📷 Gophigo Scanner</h1>
        <div id="reader"></div>
        <script>
            function onScanSuccess(decodedText, decodedResult) {
                // Stop scanning
                html5QrcodeScanner.clear();
                // Redirect the page to the verify URL directly!
                window.location.href = '/verify-ticket?qr_data=' + encodeURIComponent(decodedText);
            }
            let html5QrcodeScanner = new Html5QrcodeScanner("reader", { fps: 10, qrbox: 250 });
            html5QrcodeScanner.render(onScanSuccess);
        </script>
    </body></html>
    """
@app.get("/verify-ticket", response_class=HTMLResponse)
def verify_ticket(qr_data: str):
    try:
        parts = qr_data.split("|")
        event_code = parts[0].replace("EVENT:", "")
        ticket_ref = parts[1].replace("TICKET:", "")
    except:
        return "<h1 style='color:red;'>Invalid QR Code format.</h1><a href='/scanner'>Scan Again</a>"

    with Session(engine) as session:
        purchase = session.exec(select(Purchase).where(Purchase.reference == ticket_ref)).first()
        
        if not purchase:
            return "<h1 style='color:red; text-align:center; padding:50px;'>Fake Ticket! Not found.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"
            
        if purchase.status != "paid":
            return "<h1 style='color:red; text-align:center; padding:50px;'>Unpaid Ticket!</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"
            
        if purchase.scanned:
            return "<h1 style='color:red; text-align:center; padding:50px;'>ALREADY SCANNED! This ticket has been used.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"
            
        product = session.exec(select(Product).where(Product.title == purchase.book_title)).first()
        if not product or product.product_code != event_code:
            return "<h1 style='color:red; text-align:center; padding:50px;'>Wrong Event! This ticket is for a different match.</h1><a href='/scanner' style='display:block; text-align:center;'>Scan Again</a>"
            
        purchase.scanned = True
        session.add(purchase)
        session.commit()
        
        return f"<html><body style='background:#2ecc71; color:white; text-align:center; padding:100px; font-family:Arial;'><h1>ENTRY ALLOWED!</h1><h2>{purchase.book_title}</h2><p>Ticket ID: {purchase.reference[:8]}</p><a href='/scanner' style='background:white; color:#2ecc71; padding:15px 30px; text-decoration:none; border-radius:5px; font-weight:bold; font-size:20px;'>Scan Next Fan</a></body></html>"

