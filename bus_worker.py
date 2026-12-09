import asyncio
import logging
from datetime import datetime, timedelta, timezone
from sqlmodel import Session, select
from database import engine
from models import Purchase, CustomerWallet
from beem_service import send_beem_sms

logger = logging.getLogger(__name__)


async def _cancel_and_split_installment(session: Session, booking: Purchase, label_sw: str, cutoff_hours: int) -> None:
    """Futa nafasi isiyokamilishwa na gawa pesa kutoka kwenye 75% Escrow (50% Mteja, 25% GOPHIGO)."""
    now = datetime.now(timezone.utc)
    paid = float(booking.amount_paid or 0.0)
    customer_refund = round(paid * 0.50, 2)   # 50% ya kianzio inarudi kwa mteja
    partner_kept = round(paid * 0.25, 2)      # 25% ya kianzio tayari ilikwenda kwa mshirika siku ya 1
    gophigo_share = round(paid * 0.25, 2)     # 25% ya kianzio inabaki GOPHIGO

    booking.status = "cancelled_expired"
    if booking.format_bought == "BusTicket":
        booking.seat_number = None  # Rejesha siti sokoni
    booking.refund_amount = customer_refund
    booking.partner_share = partner_kept
    booking.gophigo_fee = gophigo_share
    booking.escrow_held = 0.0
    booking.payout_status = "settled_initial_25"
    session.add(booking)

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
            f"GOPHIGO: Muda wa kumalizia salio (saa {cutoff_hours} kabla) kwa {label_sw} #{booking.reference} "
            f"({booking.book_title}) umepita. Nafasi imefutwa na TZS {int(customer_refund):,} (50%) "
            f"imerejeshwa kwenye GOPHIGO Wallet yako. Piga *148*56*127# kuangalia salio."
        )
        await send_beem_sms(booking.phone_number, cancel_msg)


async def process_all_lipapolepole_deadlines() -> None:
    """Kagua muda wa mwisho wa malipo ya Basi (saa 24) na Hotel/Apartment (saa 48)."""
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        # --- 1. UKUMBUSHO WA BASI (Saa 30 kabla = Saa 6 kabla ya kufungwa) ---
        bus_due_soon = session.exec(
            select(Purchase).where(
                Purchase.format_bought == "BusTicket",
                Purchase.is_installment == True,
                Purchase.status == "partially_paid",
                Purchase.reminder_sent == False,
                Purchase.departure_datetime != None,
                Purchase.departure_datetime <= now + timedelta(hours=30),
                Purchase.departure_datetime > now + timedelta(hours=24),
            )
        ).all()

        for b in bus_due_soon:
            if b.phone_number:
                msg = (
                    f"UKUMBUSHO GOPHIGO: Zimebaki saa 6 tu kabla ya kufungwa malipo ya tiketi #{b.reference} "
                    f"({b.book_title}). Lipa salio TZS {int(b.balance_due):,} sasa kupitia *148*56*127# "
                    f"kuepuka tiketi kufutwa na kukatwa 50%."
                )
                if await send_beem_sms(b.phone_number, msg):
                    b.reminder_sent = True
                    session.add(b)

        # --- 2. FUTA TIKETI ZA BASI ZISIZOKAMILISHWA NDANI YA SAA 24 ---
        expired_buses = session.exec(
            select(Purchase).where(
                Purchase.format_bought == "BusTicket",
                Purchase.is_installment == True,
                Purchase.status == "partially_paid",
                Purchase.departure_datetime != None,
                Purchase.departure_datetime <= now + timedelta(hours=24),
            )
        ).all()

        for b in expired_buses:
            await _cancel_and_split_installment(session, b, "tiketi", 24)

        # --- 3. UKUMBUSHO WA HOTEL & APARTMENT (Saa 54 kabla = Saa 6 kabla ya kufungwa) ---
        stay_due_soon = session.exec(
            select(Purchase).where(
                Purchase.format_bought.in_(["Hotel", "Apartment"]),
                Purchase.is_installment == True,
                Purchase.status == "partially_paid",
                Purchase.reminder_sent == False,
                Purchase.departure_datetime != None,
                Purchase.departure_datetime <= now + timedelta(hours=54),
                Purchase.departure_datetime > now + timedelta(hours=48),
            )
        ).all()

        for s in stay_due_soon:
            if s.phone_number:
                msg = (
                    f"UKUMBUSHO GOPHIGO: Zimebaki saa 6 kabla ya kufungwa malipo ya {s.format_bought} #{s.reference} "
                    f"({s.book_title}). Lipa salio TZS {int(s.balance_due):,} kupitia *148*56*127# "
                    f"kuepuka nafasi kufutwa na kukatwa 50%."
                )
                if await send_beem_sms(s.phone_number, msg):
                    s.reminder_sent = True
                    session.add(s)

        # --- 4. FUTA NAFASI ZA HOTEL & APARTMENT NDANI YA SAA 48 ---
        expired_stays = session.exec(
            select(Purchase).where(
                Purchase.format_bought.in_(["Hotel", "Apartment"]),
                Purchase.is_installment == True,
                Purchase.status == "partially_paid",
                Purchase.departure_datetime != None,
                Purchase.departure_datetime <= now + timedelta(hours=48),
            )
        ).all()

        for s in expired_stays:
            await _cancel_and_split_installment(session, s, s.format_bought.lower(), 48)

        session.commit()


async def start_bus_deadline_loop() -> None:
    """Endesha ukaguzi wa muda wa mwisho kila baada ya dakika 10."""
    while True:
        try:
            await process_all_lipapolepole_deadlines()
        except Exception as exc:
            logger.exception(f"LipaPolepole worker error: {exc}")
        await asyncio.sleep(600)
