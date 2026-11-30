import os
import smtplib
from email.message import EmailMessage


def send_gophigo_email(to_email: str, subject: str, html_body: str) -> bool:
    """Send a branded HTML email via SMTP. Fails safely if SMTP env vars are not set."""
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    from_email = os.environ.get("SMTP_FROM", smtp_user).strip()

    if not (smtp_host and smtp_user and smtp_pass and to_email):
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Gophigo Store <{from_email}>"
    msg["To"] = to_email.strip()
    msg.set_content("Please view this message in an HTML-compatible email client.")
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception as exc:
        print(f"[Gophigo Email Warning] Could not send to {to_email}: {exc}")
        return False


def send_password_reset_email(to_email: str, full_name: str, reset_url: str) -> bool:
    html = f"""
    <div style="font-family:Poppins, Arial, sans-serif; max-width:560px; margin:auto; background:#ffffff; border:1px solid #e5e7eb; border-radius:10px; overflow:hidden;">
        <div style="background:#2c3e50; color:white; padding:20px 24px;">
            <h2 style="margin:0;">🛍️ Gophigo Security</h2>
        </div>
        <div style="padding:24px; color:#2c3e50;">
            <p>Habari <strong>{full_name}</strong>,</p>
            <p>We received a request to reset your Gophigo account password. Click the button below to choose a new password:</p>
            <p style="text-align:center; margin:28px 0;">
                <a href="{reset_url}" style="background:#3498db; color:white; padding:13px 26px; text-decoration:none; border-radius:6px; font-weight:bold; display:inline-block;">Reset My Password</a>
            </p>
            <p style="font-size:12.5px; color:#7f8c8d;">If you did not request this reset, you can safely ignore this email.</p>
        </div>
        <div style="background:#f8f9fa; color:#7f8c8d; text-align:center; padding:14px; font-size:12px;">
            &copy; 2026 Gophigo Store • Dar es Salaam, Tanzania
        </div>
    </div>
    """
    return send_gophigo_email(to_email, "Reset Your Gophigo Password", html)


def send_purchase_receipt_email(
    to_email: str,
    customer_name: str,
    item_title: str,
    category: str,
    amount_paid: float,
    reference: str,
    extra_details: str = "",
) -> bool:
    html = f"""
    <div style="font-family:Poppins, Arial, sans-serif; max-width:560px; margin:auto; background:#ffffff; border:1px solid #e5e7eb; border-radius:10px; overflow:hidden;">
        <div style="background:#2c3e50; color:white; padding:20px 24px;">
            <h2 style="margin:0;">🛍️ Gophigo Payment Receipt</h2>
        </div>
        <div style="padding:24px; color:#2c3e50;">
            <p>Ahsante <strong>{customer_name}</strong>!</p>
            <p>Your mobile money payment has been confirmed and your item is ready in your library.</p>
            <div style="background:#f8f9fa; padding:16px; border-radius:8px; border-left:4px solid #2ecc71; margin:18px 0;">
                <p style="margin:4px 0;"><strong>Item:</strong> {item_title} ({category})</p>
                <p style="margin:4px 0;"><strong>Amount Paid:</strong> {amount_paid:,.0f} TZS</p>
                <p style="margin:4px 0;"><strong>Receipt Ref:</strong> {reference}</p>
                {f'<p style="margin:4px 0;">{extra_details}</p>' if extra_details else ''}
            </div>
            <p style="text-align:center; margin:24px 0;">
                <a href="https://gophigo.co.tz/my-library" style="background:#2ecc71; color:white; padding:12px 24px; text-decoration:none; border-radius:6px; font-weight:bold; display:inline-block;">Open My Library &amp; Tickets</a>
            </p>
        </div>
        <div style="background:#f8f9fa; color:#7f8c8d; text-align:center; padding:14px; font-size:12px;">
            &copy; 2026 Gophigo Store • Tanzania
        </div>
    </div>
    """
    return send_gophigo_email(to_email, f"Gophigo Receipt: {item_title}", html)
