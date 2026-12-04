"""Response schemas for order reports."""

from pydantic import BaseModel, Field

from app.schemas.order_schema import OrderStatus


class RestaurantRevenueReport(BaseModel):
    """Delivered revenue total for one restaurant."""

    restaurant_id: str
    revenue: float = Field(..., ge=0)


class MostOrderedItemReport(BaseModel):
    """Delivered quantity total for one restaurant's historical menu item."""

    restaurant_id: str
    menu_item_id: str
    name: str
    quantity: int = Field(..., ge=1)


class OrderStatusCountReport(BaseModel):
    """Number of persisted orders currently in one lifecycle status."""

    status: OrderStatus
    count: int = Field(..., ge=1)


class OrderReportsResponse(BaseModel):
    """Platform-wide order reports; each list is empty when it has no results."""

    revenue_by_restaurant: list[RestaurantRevenueReport] = Field(
        default_factory=list,
        description="Delivered revenue, sorted by restaurant ID.",
    )
    most_ordered_items: list[MostOrderedItemReport] = Field(
        default_factory=list,
        description=(
            "Counts items from delivered orders only; sorted by quantity descending, "
            "then restaurant ID and menu item ID ascending."
        ),
    )
    order_counts_by_status: list[OrderStatusCountReport] = Field(
        default_factory=list,
        description="Counts all persisted orders, sorted by status.",
    )
