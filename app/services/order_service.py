"""Order service."""

from app.core.exceptions import CheckoutConflictError, UserNotAuthorizedError
from app.repositories.order_repository import OrderRepository
from app.schemas.order_schema import Order
from app.schemas.user_schema import Customer, User


class OrderService:
    """Order logic."""

    def __init__(self, repository: OrderRepository):
        self.repository = repository

    def get_order(self, order_id: str, current_user: User) -> Order:
        """Get an order the user is allowed to see."""
        order = Order.model_validate(self.repository.get_order(order_id))
        if isinstance(current_user, Customer) and order.customer_id != current_user.id:
            raise UserNotAuthorizedError
        return order

    def list_my_orders(self, current_user: User) -> list[Order]:
        """Get the user's orders, newest first."""
        orders = [Order.model_validate(order)
                  for order in self.repository.list_orders_for_customer(current_user.id)]
        return sorted(orders, key=lambda order: order.created_at, reverse=True)

    def update_delivery_address(
        self, order_id: str, delivery_address: str, current_user: User
    ) -> Order:
        """Change the delivery address on the customer's order before dispatch."""
        order_data = self.repository.get_order(order_id)
        if (
            not isinstance(current_user, Customer)
            or order_data["customer_id"] != current_user.id
        ):
            raise UserNotAuthorizedError
        if order_data.get("status") != "placed":
            raise CheckoutConflictError(
                "The delivery address cannot be changed for this order.",
                "The order has been dispatched or is in a terminal state.",
            )

        updated_order = self.repository.update_delivery_address(
            order_id, delivery_address
        )
        return Order.model_validate(updated_order)
