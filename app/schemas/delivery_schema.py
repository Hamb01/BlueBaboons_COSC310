"""Schemas for delivery records and delivery API requests."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

DeliveryStatus = Literal[
    "pending",
    "assigned",
    "out_for_delivery",
    "delivered",
]


class DeliveryDriver(BaseModel):
    """Driver identity snapshot stored on a delivery."""

    user_id: str
    name: str


class Delivery(BaseModel):
    """Persisted delivery details linked to an order."""

    id: str
    order_id: str
    status: DeliveryStatus = "pending"
    delivery_address: str
    assigned_driver: Optional[DeliveryDriver] = None


class DeliveryDriverAssignment(BaseModel):
    """Request body for assigning a SupportStaff driver to a delivery."""

    model_config = ConfigDict(extra="forbid")

    driver_id: str = Field(..., min_length=1)

    @field_validator("driver_id")
    @classmethod
    def require_nonempty_driver_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty or whitespace")
        return value


class DeliveryStatusUpdate(BaseModel):
    """Request body for advancing a delivery's progress."""

    model_config = ConfigDict(extra="forbid")

    status: DeliveryStatus


class CustomerDeliveryResponse(BaseModel):
    """Delivery information visible to the customer who placed the order."""

    status: DeliveryStatus
    delivery_address: str
    driver_name: Optional[str] = None
