"""Order and order-lifecycle business logic."""

from decimal import Decimal
from typing import Optional

from app.core.exceptions import (
    CheckoutConflictError,
    InvalidRequestError,
    UserNotAuthorizedError,
)
from app.repositories.jsonstore import JsonStore, data_lock, serialized
from app.repositories.order_repository import OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.order_schema import Order, OrderStatus
from app.schemas.user_schema import (
    Customer,
    RestaurantAdmin,
    RestaurantOwner,
    DeliveryDriver,
    User,
)
from app.services.user_service import UserService

ORDER_TRANSITIONS = {
    "placed": {"preparing", "cancelled"},
    "preparing": {"ready"},
    "ready": {"out_for_delivery"},
    "out_for_delivery": {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}
ORDER_SERVICE_STATUSES = {"preparing", "ready"}


class OrderService:
    """Order logic and state-transition authorization."""

    _transition_lock = data_lock

    def __init__(
        self,
        repository: OrderRepository,
        restaurant_repository: Optional[RestaurantRepository] = None,
        user_service: Optional[UserService] = None,
    ):
        self.repository = repository
        self.restaurant_repository = restaurant_repository or RestaurantRepository(
            data_dir=repository.data_dir
        )
        self.user_service = user_service or UserService(
            UserRepository(repository.data_dir)
        )
        self.operation_store = JsonStore(
            repository.data_dir / "OrderOperations.json"
        )
        self.recover_pending_cancellations()

    def get_order(self, order_id: str, current_user: User) -> Order:
        """Get an order an authenticated user is allowed to see."""
        order_data = self.repository.get_order(order_id)
        self.authorize_order_access(order_data, current_user)
        return Order.model_validate(order_data)

    def list_my_orders(self, current_user: User) -> list[Order]:
        """Get a customer's orders, newest first."""
        if not isinstance(current_user, Customer):
            raise UserNotAuthorizedError(forbidden_action="view customer orders")
        orders = [
            Order.model_validate(order)
            for order in self.repository.list_orders_for_customer(current_user.id)
        ]
        return sorted(orders, key=lambda order: order.created_at, reverse=True)

    def list_orders_for_restaurant(
        self, restaurant_id: str, current_user: User
    ) -> list[Order]:
        """List orders for a restaurant the user is permitted to access."""
        self.restaurant_repository.get_restaurant_data(restaurant_id)
        self.authorize_restaurant_access(restaurant_id, current_user)
        return [
            Order.model_validate(order)
            for order in self.repository.list_orders_for_restaurant(restaurant_id)
        ]

    def transition_order_status(
        self, order_id: str, new_status: OrderStatus, current_user: User
    ) -> Order:
        """Advance an order through restaurant-owned lifecycle states."""
        if new_status not in ORDER_SERVICE_STATUSES:
            raise CheckoutConflictError(
                "This order status must be changed through its owning workflow."
            )
        return self.apply_status_transition(order_id, new_status, current_user)

    def cancel_order(self, order_id: str, current_user: User) -> Order:
        """Cancel the customer's own order while it is still placed."""
        with self._transition_lock:
            self.recover_pending_cancellations()
            self.repository.orders = self.repository.store.load()
            if not isinstance(current_user, Customer):
                raise UserNotAuthorizedError(forbidden_action="cancel an order")

            order_data = self.repository.get_order(order_id)
            if order_data["customer_id"] != current_user.id:
                raise UserNotAuthorizedError(
                    forbidden_action="cancel another customer's order"
                )
            if order_data.get("status", "placed") != "placed":
                raise CheckoutConflictError(
                    "Only placed orders can be cancelled.",
                    "The order has already progressed or is terminal.",
                )

            refund_amount = Decimal(str(order_data.get("total", 0)))
            if refund_amount < 0:
                raise InvalidRequestError("An order refund cannot be negative.")

            transaction_id = f"order-cancellation:{order_id}"
            operations = self.operation_store.load()
            operations[order_id] = {
                "kind": "cancellation",
                "customer_id": current_user.id,
                "refund_amount": str(refund_amount),
                "transaction_id": transaction_id,
            }
            self.operation_store.save(operations)
            self.recover_pending_cancellations()

            self.repository.orders = self.repository.store.load()
            return Order.model_validate(self.repository.get_order(order_id))

    def apply_status_transition(
        self, order_id: str, new_status: OrderStatus, current_user: User
    ) -> Order:
        """Validate, authorize, and persist a valid lifecycle transition."""
        with self._transition_lock:
            self.recover_pending_cancellations()
            self.repository.orders = self.repository.store.load()
            order_data = self.repository.get_order(order_id)
            self.authorize_restaurant_access(
                order_data["restaurant_id"], current_user
            )

            current_status = order_data.get("status", "placed")
            if new_status not in ORDER_TRANSITIONS.get(current_status, set()):
                raise CheckoutConflictError(
                    f"Order cannot transition from {current_status} to {new_status}."
                )

            updated_order = self.repository.update_order_status(
                order_id, new_status
            )
            return Order.model_validate(updated_order)

    def recover_pending_cancellations(self) -> None:
        """Complete journaled cancellations and their idempotent balance refunds."""
        with self._transition_lock:
            operations = self.operation_store.load()
            if not operations:
                return

            for order_id, operation in operations.items():
                if operation.get("kind") != "cancellation":
                    raise InvalidRequestError(
                        f"Unknown order operation for {order_id}."
                    )

                self.repository.orders = self.repository.store.load()
                order_data = self.repository.get_order(order_id)
                order_status = order_data.get("status", "placed")
                if order_status == "placed":
                    self.repository.update_order_status(order_id, "cancelled")
                elif order_status != "cancelled":
                    raise CheckoutConflictError(
                        f"Cannot recover cancellation for order {order_id} "
                        f"from status {order_status}."
                    )

                self.user_service.refund_customer(
                    operation["customer_id"],
                    Decimal(operation["refund_amount"]),
                    transaction_id=operation["transaction_id"],
                )

            self.operation_store.save({})

    def authorize_order_access(
        self, order_data: dict, current_user: User
    ) -> None:
        if isinstance(current_user, Customer):
            if order_data["customer_id"] != current_user.id:
                raise UserNotAuthorizedError(
                    forbidden_action="view another customer's order"
                )
            return
        self.authorize_restaurant_access(order_data["restaurant_id"], current_user)

    def authorize_restaurant_access(
        self, restaurant_id: str, current_user: User
    ) -> None:
        if isinstance(current_user, RestaurantOwner):
            restaurant = self.restaurant_repository.get_restaurant_data(restaurant_id)
            if restaurant.get("owner_id") != current_user.id:
                raise UserNotAuthorizedError(
                    forbidden_action="access orders for another restaurant"
                )
            return
        if isinstance(current_user, RestaurantAdmin):
            return
        if isinstance(current_user, DeliveryDriver):
            if restaurant_id in current_user.assigned_restaurants:
                return
        raise UserNotAuthorizedError(forbidden_action="access restaurant orders")

    @serialized
    def update_delivery_address(
        self, order_id: str, delivery_address: str, current_user: User
    ) -> Order:
        """Change the delivery address on the customer's order before dispatch."""
        self.repository.orders = self.repository.store.load()
        order_data = self.repository.get_order(order_id)
        if (
            not isinstance(current_user, Customer)
            or order_data["customer_id"] != current_user.id
        ):
            raise UserNotAuthorizedError
        if order_data.get("fulfillment_method") == "pickup":
            raise CheckoutConflictError("Pickup orders do not have a delivery address.")
        if order_data.get("status") != "placed":
            raise CheckoutConflictError(
                "The delivery address cannot be changed for this order.",
                "The order has been dispatched or is in a terminal state.",
            )

        updated_order = self.repository.update_delivery_address(
            order_id, delivery_address
        )
        return Order.model_validate(updated_order)
