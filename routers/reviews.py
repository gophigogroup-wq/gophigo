from datetime import datetime, timezone
from html import escape
from typing import Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Field, SQLModel, Session, select

from database import engine
from models import Customer, Product, Purchase
from security import get_signed_cookie

router = APIRouter()


class ProductReview(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(index=True)
    author_id: int = Field(index=True)
    customer_id: int = Field(index=True)
    customer_name: str
    rating: int = Field(default=5)
    comment: str = Field(default="")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


SQLModel.metadata.create_all(engine)


def _shared_ui():
    from fastpai import get_navbar, FOOTER
    return get_navbar, FOOTER


def _stars_html(rating: int) -> str:
    r = max(1, min(5, int(rating or 5)))
    return "★" * r + "☆" * (5 - r)


@router.get("/reviews/{product_id}", response_class=HTMLResponse)
def product_reviews_page(request: Request, product_id: int, msg: str = ""):
    get_navbar, FOOTER = _shared_ui()
    customer_email = get_signed_cookie(request, "customer_email")

    with Session(engine) as session:
        product = session.get(Product, product_id)
        if not product:
            return HTMLResponse(
                content=f"{get_navbar(request)}<div style='text-align:center; padding:60px;'><h2>Listing Not Found</h2><a href='/'>Back to Store</a></div>{FOOTER}",
                status_code=404,
            )

        reviews = session.exec(
            select(ProductReview)
            .where(ProductReview.product_id == product.id)
            .order_by(ProductReview.id.desc())
        ).all()

        total_reviews = len(reviews)
        avg_rating = round(sum(r.rating for r in reviews) / total_reviews, 1) if total_reviews else 5.0

        can_review = False
        existing_review = None
        if customer_email:
            customer = session.exec(select(Customer).where(Customer.email == customer_email)).first()
            if customer:
                paid_purchase = session.exec(
                    select(Purchase).where(
                        Purchase.customer_id == customer.id,
                        Purchase.author_id == product.author_id,
                        Purchase.book_title == product.title,
                    )
                ).first()
                if paid_purchase and str(paid_purchase.status or "").lower() in ["paid", "completed", "success"]:
                    can_review = True
                    existing_review = session.exec(
                        select(ProductReview).where(
                            ProductReview.product_id == product.id,
                            ProductReview.customer_id == customer.id,
                        )
                    ).first()

        alert_html = ""
        if msg == "saved":
            alert_html = "<div style='background:#d4edda; color:#155724; padding:12px 16px; border-radius:8px; margin-bottom:18px; font-weight:600;'>✅ Ahsante! Verified review yako imehifadhiwa.</div>"
        elif msg == "not_verified":
            alert_html = "<div style='background:#fff3cd; color:#856404; padding:12px 16px; border-radius:8px; margin-bottom:18px; font-weight:600;'>⚠️ Unahitaji kununua bidhaa hii kwanza kabla ya kuandika review.</div>"

        form_html = ""
        if can_review:
            default_rating = existing_review.rating if existing_review else 5
            default_comment = escape(existing_review.comment) if existing_review else ""
            btn_label = "Update My Review" if existing_review else "Submit Verified Review"
            options_html = ""
            for val in [5, 4, 3, 2, 1]:
                sel = "selected" if val == default_rating else ""
                options_html += f"<option value='{val}' {sel}>{val} ★ — {'Excellent' if val==5 else 'Very Good' if val==4 else 'Good' if val==3 else 'Fair' if val==2 else 'Poor'}</option>"

            form_html = f"""
            <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); margin-bottom:24px; border-left:5px solid #2ecc71;">
                <h3 style="margin:0 0 10px; color:#2c3e50;">✍️ Write a Verified Buyer Review</h3>
                <form action="/reviews/{product.id}" method="POST">
                    <div style="margin-bottom:12px;">
                        <label style="display:block; font-weight:600; font-size:13.5px; margin-bottom:5px;">Rating:</label>
                        <select name="rating" style="width:100%; padding:10px; border:1px solid #ddd; border-radius:6px; font-size:14px;">
                            {options_html}
                        </select>
                    </div>
                    <div style="margin-bottom:14px;">
                        <label style="display:block; font-weight:600; font-size:13.5px; margin-bottom:5px;">Your Experience:</label>
                        <textarea name="comment" rows="3" required placeholder="Share what you loved about {escape(product.title)}..." style="width:100%; padding:10px; border:1px solid #ddd; border-radius:6px; font-size:14px;">{default_comment}</textarea>
                    </div>
                    <button type="submit" style="background:#2ecc71; color:white; border:none; padding:11px 20px; border-radius:6px; font-weight:bold; cursor:pointer;">{btn_label}</button>
                </form>
            </div>
            """
        else:
            back_checkout = f"/hotel/{product.id}" if product.category == "Hotel" else f"/checkout-product/{product.id}"
            form_html = f"""
            <div style="background:#eef7ff; padding:16px 20px; border-radius:10px; margin-bottom:22px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <span style="color:#1d6fa5; font-size:13.5px;">Only <strong>Verified Buyers</strong> who completed payment can post a review.</span>
                <a href="{back_checkout}" style="background:#3498db; color:white; padding:9px 16px; border-radius:6px; text-decoration:none; font-weight:bold; font-size:13px;">Buy / Book Now</a>
            </div>
            """

        reviews_list_html = ""
        for r in reviews:
            dt_str = r.created_at.strftime("%d %b %Y") if r.created_at else ""
            reviews_list_html += f"""
            <div style="background:white; padding:18px 20px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.05); margin-bottom:14px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                    <div>
                        <strong style="color:#2c3e50;">{escape(r.customer_name)}</strong>
                        <span style="background:#d4edda; color:#155724; padding:2px 8px; border-radius:12px; font-size:11px; font-weight:700; margin-left:6px;">✓ Verified Buyer</span>
                    </div>
                    <div style="color:#f39c12; font-size:16px; letter-spacing:1px;">{_stars_html(r.rating)} <small style="color:#95a5a6; font-size:12px;">({dt_str})</small></div>
                </div>
                <p style="margin:0; color:#444; font-size:14px; line-height:1.55;">{escape(r.comment)}</p>
            </div>
            """

        if not reviews_list_html:
            reviews_list_html = """
            <div style="background:white; padding:35px 20px; border-radius:10px; text-align:center; color:#7f8c8d;">
                No reviews yet. Be the first verified buyer to share your feedback!
            </div>
            """

        checkout_url = f"/hotel/{product.id}" if product.category == "Hotel" else f"/checkout-product/{product.id}"
        return HTMLResponse(
            content=f"""
            <html><head><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Reviews: {escape(product.title)} | Gophigo</title></head>
            <body style="font-family:Poppins, Arial, sans-serif; background:#f4f4f4; margin:0;">
                {get_navbar(request)}
                <div style="max-width:820px; margin:28px auto; padding:0 15px;">
                    {alert_html}
                    <div style="background:white; padding:22px; border-radius:12px; box-shadow:0 4px 12px rgba(0,0,0,0.06); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:14px; margin-bottom:22px;">
                        <div>
                            <span style="background:#eef7ff; color:#1d6fa5; padding:3px 9px; border-radius:4px; font-size:11.5px; font-weight:700;">{escape(product.category)}</span>
                            <h1 style="margin:6px 0 4px; font-size:22px; color:#2c3e50;">{escape(product.title)}</h1>
                            <div style="color:#f39c12; font-size:16px; font-weight:bold;">★ {avg_rating} / 5.0 <span style="color:#7f8c8d; font-weight:normal; font-size:13.5px;">({total_reviews} verified review(s))</span></div>
                        </div>
                        <a href="{checkout_url}" style="background:#2c3e50; color:white; padding:10px 18px; border-radius:7px; text-decoration:none; font-weight:bold; font-size:13.5px;">← Back to Listing</a>
                    </div>
                    {form_html}
                    {reviews_list_html}
                </div>
                {FOOTER}
            </body></html>
            """
        )


@router.post("/reviews/{product_id}")
def submit_product_review(
    request: Request,
    product_id: int,
    rating: int = Form(5),
    comment: str = Form(...),
):
    customer_email = get_signed_cookie(request, "customer_email")
    if not customer_email:
        return RedirectResponse(url=f"/customer-login?next=/reviews/{product_id}", status_code=303)

    with Session(engine) as session:
        customer = session.exec(select(Customer).where(Customer.email == customer_email)).first()
        product = session.get(Product, product_id)
        if not customer or not product:
            return RedirectResponse(url="/", status_code=303)

        paid_purchase = session.exec(
            select(Purchase).where(
                Purchase.customer_id == customer.id,
                Purchase.author_id == product.author_id,
                Purchase.book_title == product.title,
            )
        ).first()
        if not paid_purchase or str(paid_purchase.status or "").lower() not in ["paid", "completed", "success"]:
            return RedirectResponse(url=f"/reviews/{product_id}?msg=not_verified", status_code=303)

        clean_rating = max(1, min(5, int(rating)))
        clean_comment = comment.strip()[:1000]

        existing = session.exec(
            select(ProductReview).where(
                ProductReview.product_id == product.id,
                ProductReview.customer_id == customer.id,
            )
        ).first()

        if existing:
            existing.rating = clean_rating
            existing.comment = clean_comment
            existing.created_at = datetime.now(timezone.utc)
            session.add(existing)
        else:
            session.add(
                ProductReview(
                    product_id=product.id,
                    author_id=product.author_id,
                    customer_id=customer.id,
                    customer_name=customer.fullname,
                    rating=clean_rating,
                    comment=clean_comment,
                )
            )
        session.commit()

    return RedirectResponse(url=f"/reviews/{product_id}?msg=saved", status_code=303)
