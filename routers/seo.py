from datetime import datetime, timezone
from html import escape
from fastapi import APIRouter
from fastapi.responses import Response
from sqlmodel import Session, select

from database import engine
from models import Author, Product

router = APIRouter()

BASE_URL = "https://www.gophigo.co.tz"


@router.get("/robots.txt")
def robots_txt():
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /author-dashboard\n"
        "Disallow: /employee-dashboard\n"
        "Disallow: /my-library\n"
        "Disallow: /payouts\n"
        "Disallow: /promotions\n"
        "Disallow: /analytics\n"
        f"\nSitemap: {BASE_URL}/sitemap.xml\n"
    )
    return Response(content=content, media_type="text/plain")


@router.get("/sitemap.xml")
def dynamic_sitemap_xml():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    static_paths = [
        ("/", "1.0", "daily"),
        ("/login", "0.6", "monthly"),
        ("/customer-login", "0.6", "monthly"),
        ("/register-author", "0.7", "monthly"),
    ]

    urls_xml = []
    for path, priority, freq in static_paths:
        loc = escape(f"{BASE_URL}{path}")
        urls_xml.append(
            f"  <url>\n"
            f"    <loc>{loc}</loc>\n"
            f"    <lastmod>{today}</lastmod>\n"
            f"    <changefreq>{freq}</changefreq>\n"
            f"    <priority>{priority}</priority>\n"
            f"  </url>"
        )

    with Session(engine) as session:
        products = session.exec(
            select(Product)
            .where(Product.status == "Approved", Product.is_hidden == False)
            .order_by(Product.id.desc())
        ).all()

        for p in products:
            path = f"/hotel/{p.id}" if p.category == "Hotel" else f"/checkout-product/{p.id}"
            loc = escape(f"{BASE_URL}{path}")
            urls_xml.append(
                f"  <url>\n"
                f"    <loc>{loc}</loc>\n"
                f"    <lastmod>{today}</lastmod>\n"
                f"    <changefreq>weekly</changefreq>\n"
                f"    <priority>0.85</priority>\n"
                f"  </url>"
            )

        authors = session.exec(select(Author).order_by(Author.id.desc())).all()
        for a in authors:
            slug = a.author_reg_no if a.author_reg_no else str(a.id)
            loc = escape(f"{BASE_URL}/partner/{slug}")
            urls_xml.append(
                f"  <url>\n"
                f"    <loc>{loc}</loc>\n"
                f"    <lastmod>{today}</lastmod>\n"
                f"    <changefreq>weekly</changefreq>\n"
                f"    <priority>0.80</priority>\n"
                f"  </url>"
            )

    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls_xml)
        + "\n</urlset>\n"
    )
    return Response(content=xml_body, media_type="application/xml")
