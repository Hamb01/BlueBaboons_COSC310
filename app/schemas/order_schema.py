"""Schemas for orders created at checkout."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FulfillmentMethod = Literal["delivery", "pickup"]

OrderStatus = Literal[
    "placed",
    "preparing",
    "ready",
    "out_for_delivery",
    "delivered",
    "cancelled",
]


class OrderItem(BaseModel):
    """One item in an order."""

    menu_item_id: str
    name: str
    unit_price: float = Field(..., ge=0)
    quantity: int = Field(..., ge=1)


class CheckoutRequest(BaseModel):
    """Optional fulfillment selection for an active cart."""

    model_config = ConfigDict(extra="forbid")

    fulfillment_method: FulfillmentMethod = "delivery"


class DeliveryAddressSnapshot(BaseModel):
    """The customer's complete delivery address at checkout."""

    address: str
    city: str
    province: str
    postal_code: str


class Order(BaseModel):
    """A placed order."""

    id: str = Field(..., description="Order id, e.g. o01")
    customer_id: str
    restaurant_id: str
    restaurant_name: str | None = None
    status: OrderStatus = "placed"
    fulfillment_method: FulfillmentMethod = "delivery"
    delivery_address: str | None = None
    checkout_delivery_address: str | None = None
    checkout_delivery_address_details: DeliveryAddressSnapshot | None = None
    pickup_address: str | None = None
    items: list[OrderItem]
    subtotal: float = Field(..., ge=0)
    total: float = Field(..., ge=0)
    created_at: str = Field(..., description="When the order was placed (ISO 8601, UTC)")


class OrderStatusUpdate(BaseModel):
    """Request body for an order status transition."""

    model_config = ConfigDict(extra="forbid")

    status: OrderStatus


class OrderDeliveryAddressUpdate(BaseModel):
    """Request body for changing an order's delivery address."""

    model_config = ConfigDict(extra="forbid")

    delivery_address: str = Field(..., min_length=1)

    @field_validator("delivery_address")
    @classmethod
    def require_nonempty_address(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty or whitespace")
        return value
