"""Delivery-owned order lifecycle operations."""

from app.core.exceptions import CheckoutConflictError
from app.schemas.order_schema import Order, OrderStatus
from app.schemas.user_schema import User
from app.services.order_service import OrderService

DELIVERY_SERVICE_STATUSES = {"out_for_delivery", "delivered"}


class DeliveryService:
    """Entry point for order transitions owned by the delivery workflow."""

    def __init__(self, order_service: OrderService):
        self.order_service = order_service

    def transition_status(
        self, order_id: str, new_status: OrderStatus, current_user: User
    ) -> Order:
        """Advance an order through delivery-owned lifecycle states."""
        if new_status not in DELIVERY_SERVICE_STATUSES:
            raise CheckoutConflictError(
                "This is not a delivery-owned order status."
            )
        return self.order_service.apply_status_transition(
            order_id, new_status, current_user
        )
