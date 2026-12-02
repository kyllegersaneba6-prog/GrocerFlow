"""Order-value summaries and best-selling products for the Admin dashboard."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import Order, OrderItem

PHILIPPINE_TIME = timezone(timedelta(hours=8), name="PHT")


@dataclass(frozen=True, slots=True)
class TopProduct:
    """Order-item snapshot aggregate for one best-selling product entry."""

    sku: str
    name: str
    units_sold: int
    order_value_centavos: int


@dataclass(frozen=True, slots=True)
class SalesDashboardData:
    """Daily, weekly, monthly and yearly order totals plus ranked products."""

    today_label: str
    week_label: str
    month_label: str
    year_label: str
    today_order_count: int
    today_order_value_centavos: int
    week_order_count: int
    week_order_value_centavos: int
    month_order_count: int
    month_order_value_centavos: int
    year_order_count: int
    year_order_value_centavos: int
    top_products: list[TopProduct]


async def get_sales_dashboard_data(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> SalesDashboardData:
    """Summarize Philippine calendar day/week/month/year and rank this week's items.

    Order timestamps are persisted as naive UTC by the current application. The
    report converts Philippine midnight boundaries to UTC and counts order value,
    since checkout does not process or record payments.
    """
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment_utc = moment.astimezone(UTC)
    moment_utc_naive = moment_utc.replace(tzinfo=None)
    local_now = moment_utc.astimezone(PHILIPPINE_TIME)
    local_midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    local_week_start = local_midnight - timedelta(days=local_midnight.weekday())
    local_month_start = local_midnight.replace(day=1)
    local_year_start = local_midnight.replace(month=1, day=1)
    day_start_utc = local_midnight.astimezone(UTC).replace(tzinfo=None)
    week_start_utc = local_week_start.astimezone(UTC).replace(tzinfo=None)
    month_start_utc = local_month_start.astimezone(UTC).replace(tzinfo=None)
    year_start_utc = local_year_start.astimezone(UTC).replace(tzinfo=None)

    today_count, today_value = (
        await session.execute(
            select(
                func.count(Order.id),
                func.coalesce(func.sum(Order.total_centavos), 0),
            ).where(
                Order.is_cancelled.is_(False),
                Order.created_at >= day_start_utc,
                Order.created_at < moment_utc_naive,
            )
        )
    ).one()
    week_count, week_value = (
        await session.execute(
            select(
                func.count(Order.id),
                func.coalesce(func.sum(Order.total_centavos), 0),
            ).where(
                Order.is_cancelled.is_(False),
                Order.created_at >= week_start_utc,
                Order.created_at < moment_utc_naive,
            )
        )
    ).one()

    month_count, month_value = (
        await session.execute(
            select(
                func.count(Order.id),
                func.coalesce(func.sum(Order.total_centavos), 0),
            ).where(
                Order.is_cancelled.is_(False),
                Order.created_at >= month_start_utc,
                Order.created_at < moment_utc_naive,
            )
        )
    ).one()
    year_count, year_value = (
        await session.execute(
            select(
                func.count(Order.id),
                func.coalesce(func.sum(Order.total_centavos), 0),
            ).where(
                Order.is_cancelled.is_(False),
                Order.created_at >= year_start_utc,
                Order.created_at < moment_utc_naive,
            )
        )
    ).one()

    quantity_sum = func.sum(OrderItem.quantity)
    item_value_sum = func.sum(OrderItem.line_total_centavos)
    top_result = await session.execute(
        select(
            OrderItem.sku_snapshot,
            OrderItem.name_snapshot,
            quantity_sum,
            item_value_sum,
        )
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.is_cancelled.is_(False),
            Order.created_at >= week_start_utc,
            Order.created_at < moment_utc_naive,
        )
        .group_by(OrderItem.sku_snapshot, OrderItem.name_snapshot)
        .order_by(quantity_sum.desc(), item_value_sum.desc(), OrderItem.name_snapshot)
        .limit(5)
    )

    return SalesDashboardData(
        today_label=local_now.strftime("%b %d, %Y PHT"),
        week_label=(
            f"{local_week_start.strftime('%b %d')} – "
            f"{local_now.strftime('%b %d, %Y PHT')}"
        ),
        month_label=(
            f"{local_month_start.strftime('%b %d')} – "
            f"{local_now.strftime('%b %d, %Y PHT')}"
        ),
        year_label=(
            f"{local_year_start.strftime('%b %d')} – "
            f"{local_now.strftime('%b %d, %Y PHT')}"
        ),
        today_order_count=int(today_count or 0),
        today_order_value_centavos=int(today_value or 0),
        week_order_count=int(week_count or 0),
        week_order_value_centavos=int(week_value or 0),
        month_order_count=int(month_count or 0),
        month_order_value_centavos=int(month_value or 0),
        year_order_count=int(year_count or 0),
        year_order_value_centavos=int(year_value or 0),
        top_products=[
            TopProduct(
                sku=sku,
                name=name,
                units_sold=int(units_sold or 0),
                order_value_centavos=int(order_value or 0),
            )
            for sku, name, units_sold, order_value in top_result.all()
        ],
    )
