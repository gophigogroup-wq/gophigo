import asyncio
import logging
from datetime import datetime, timedelta, timezone
from sqlmodel import Session, select
from database import engine
from models import Purchase, CustomerWallet
from beem_service import send_beem_sms

logger = logging.getLogger(__name__)


async def process_bus_lipapolepole_deadlines() -> None:
    """Enforce 24-hour bus LipaPolepole cutoff, 50/25/25 split, and 30-hour reminders."""
    now = datetime.now(timezone.utc)
    reminder_cutoff = now + timedelta(hours=30)

    with Session(engine) as session:
        # 1. Send 6-hour advance warning (at T - 30 hours before departure)
        due_soon = session.exec(
            select(Purchase).where(
                Purchase.format_bought == "BusTicket",
                Purchase.is_installment == True,
                Purchase.status == "partially_paid",
                Purchase.reminder_sent == False,
                Purchase.departure_datetime != None,
                Purchase.departure_datetime <= reminder_cutoff,
                Purchase.departure_datetime > now + timedelta(hours=24),
            )
        ).all()

        for booking in due_soon:
            if booking.phone_number:
                msg = (
                    f"UKUMBUSHO GOPHIGO: Zimebaki saa 6 tu kabla ya kufungwa malipo ya tiketi #{booking.reference} "
                    f"({booking.book_title}). Lipa salio la TZS {int(booking.balance_due):,} sasa kupitia *148*56*127# "
                    f"kuepuka tiketi kufutwa na kukatwa 50%."
                )
                sent = await send_beem_sms(booking.phone_number, msg)
                if sent:
                    booking.reminder_sent = True
                    session.add(booking)

        # 2. Auto-cancel unpaid bookings within 24 hours of departure
        expired_bookings = session.exec(
            select(Purchase).where(
                Purchase.format_bought == "BusTicket",
                Purchase.is_installment == True,
                Purchase.status == "partially_paid",
                Purchase.departure_datetime != None,
                Purchase.departure_datetime <= now + timedelta(hours=24),
            )
        ).all()

        for booking in expired_bookings:
            paid = float(booking.amount_paid or 0.0)
            customer_refund = round(paid * 0.50, 2)   # 50% back to customer wallet
            bus_owner_share = round(paid * 0.25, 2)   # 25% to bus owner
            gophigo_share = round(paid * 0.25, 2)     # 25% to GOPHIGO

            booking.status = "cancelled_expired"
            booking.seat_number = None  # Releases seat back to available pool immediately
            booking.refund_amount = customer_refund
            booking.partner_share = bus_owner_share
            booking.gophigo_fee = gophigo_share
            booking.payout_status = "ready_for_settlement"
            session.add(booking)

            # Credit 50% to CustomerWallet
            wallet = session.exec(
                select(CustomerWallet).where(CustomerWallet.customer_id == booking.customer_id)
            ).first()
            if not wallet:
                wallet = CustomerWallet(
                    customer_id=booking.customer_id,
                    phone_number=booking.phone_number,
                    balance=customer_refund,
                )
            else:
                wallet.balance = round(wallet.balance + customer_refund, 2)
                wallet.updated_at = now
            session.add(wallet)

            session.commit()

            if booking.phone_number:
                cancel_msg = (
                    f"GOPHIGO: Muda wa kumalizia salio (saa 24 kabla ya safari) kwa tiketi #{booking.reference} "
                    f"({booking.book_title}) umepita. Tiketi imefutwa na TZS {int(customer_refund):,} (50%) "
                    f"imerejeshwa kwenye GOPHIGO Wallet yako. Piga *148*56*127# kuangalia salio."
                )
                await send_beem_sms(booking.phone_number, cancel_msg)

        session.commit()


async def start_bus_deadline_loop() -> None:
    """Run deadline check every 10 minutes in the background."""
    while True:
        try:
            await process_bus_lipapolepole_deadlines()
        except Exception as exc:
            logger.exception(f"Bus LipaPolepole worker error: {exc}")
        await asyncio.sleep(600)  # 10 minutes
