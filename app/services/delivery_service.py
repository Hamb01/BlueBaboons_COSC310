"""Delivery workflow, authorization, and order-state coordination."""

from pathlib import Path
from threading import RLock
from typing import Optional

from app.core.exceptions import (
    CheckoutConflictError,
    DeliveryNotFoundError,
    UserNotAuthorizedError,
)
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.jsonstore import JsonStore
from app.repositories.user_repository import UserRepository
from app.schemas.delivery_schema import (
    CustomerDeliveryResponse,
    Delivery,
    DeliveryDriver,
    DeliveryStatus,
)
from app.schemas.order_schema import Order, OrderStatus
from app.schemas.user_schema import (
    Customer,
    DeliveryDriver as DeliveryDriverUser,
    User,
)
from app.services.order_service import ORDER_TRANSITIONS, OrderService

DELIVERY_TRANSITIONS = {
    "pending": {"assigned"},
    "assigned": {"out_for_delivery"},
    "out_for_delivery": {"delivered"},
    "delivered": set(),
}
DELIVERY_ORDER_STATUSES = {"out_for_delivery", "delivered"}


class DeliveryService:
    """Coordinates deliveries and the related order lifecycle transitions."""

    _transition_lock = RLock()

    def __init__(
        self,
        order_service: OrderService,
        delivery_repository: Optional[DeliveryRepository] = None,
        user_repository: Optional[UserRepository] = None,
    ):
        self.order_service = order_service
        data_dir: Path = order_service.repository.data_dir
        self.delivery_repository = delivery_repository or DeliveryRepository(data_dir)
        self.user_repository = user_repository or UserRepository(data_dir)
        self.operation_store = JsonStore(data_dir / "DeliveryOperations.json")
        self._recover_pending_operations()

    def create_delivery(self, order_id: str, current_user: User) -> Delivery:
        """Create a delivery for an authorized operator's ready order."""
        order_data = self.order_service.repository.get_order(order_id)
        self._authorize_operator(order_data, current_user)
        if order_data.get("fulfillment_method") == "pickup":
            raise CheckoutConflictError("A delivery cannot be created for a pickup order.")
        if order_data.get("status", "placed") != "ready":
            raise CheckoutConflictError(
                "A delivery can only be created for a ready order."
            )

        delivery_data = self.delivery_repository.create_delivery(
            {
                "order_id": order_id,
                "delivery_address": order_data["delivery_address"],
            }
        )
        return Delivery.model_validate(delivery_data)

    def get_delivery(self, delivery_id: str, current_user: User) -> Delivery:
        """Return full delivery data to an authorized restaurant operator."""
        delivery_data = self._require_delivery(delivery_id)
        order_data = self.order_service.repository.get_order(
            delivery_data["order_id"]
        )
        self._authorize_operator(order_data, current_user)
        return Delivery.model_validate(delivery_data)

    def list_restaurant_deliveries(
        self, restaurant_id: str, current_user: User
    ) -> list[Delivery]:
        """List delivery records for a restaurant the user may access."""
        self.order_service.restaurant_repository.get_restaurant_data(restaurant_id)
        self.order_service.authorize_restaurant_access(restaurant_id, current_user)
        orders = self.order_service.repository.list_orders_for_restaurant(restaurant_id)
        deliveries = self.delivery_repository.list_deliveries_for_orders(
            {order["id"] for order in orders}
        )
        return [Delivery.model_validate(delivery) for delivery in deliveries]

    def list_restaurant_drivers(
        self, restaurant_id: str, current_user: User
    ) -> list[DeliveryDriver]:
        """List eligible active drivers for a restaurant the user may access."""
        self.order_service.restaurant_repository.get_restaurant_data(restaurant_id)
        self.order_service.authorize_restaurant_access(restaurant_id, current_user)
        return [
            DeliveryDriver(user_id=driver.id, name=driver.name)
            for driver in self.user_repository.list_active_delivery_drivers_for_restaurant(
                restaurant_id
            )
        ]

    def get_customer_delivery(
        self, order_id: str, current_user: User
    ) -> CustomerDeliveryResponse:
        """Return delivery details only to the customer who placed the order."""
        if not isinstance(current_user, Customer):
            raise UserNotAuthorizedError(
                forbidden_action="view customer delivery details"
            )

        order_data = self.order_service.repository.get_order(order_id)
        self._authorize_customer_order(order_data, current_user)
        delivery_data = self.delivery_repository.get_delivery_for_order(order_id)
        if delivery_data is None:
            raise DeliveryNotFoundError(order_id)
        return self._customer_response(delivery_data)

    def assign_driver(
        self, delivery_id: str, driver_id: str, current_user: User
    ) -> Delivery:
        """Assign a restaurant-authorized delivery driver before dispatch."""
        with self._transition_lock:
            self._recover_pending_operations()
            delivery_data = self._require_delivery(delivery_id)
            order_data = self.order_service.repository.get_order(
                delivery_data["order_id"]
            )
            self._authorize_operator(order_data, current_user)
            if delivery_data.get("status") not in {"pending", "assigned"}:
                raise CheckoutConflictError(
                    "A driver can only be assigned before the delivery is dispatched."
                )

            driver = self.user_repository.get_user_data_from_id(driver_id)
            if (
                not isinstance(driver, DeliveryDriverUser)
                or order_data["restaurant_id"] not in driver.assigned_restaurants
            ):
                raise UserNotAuthorizedError(
                    forbidden_action="assign a driver outside the restaurant"
                )

            updated_delivery = self.delivery_repository.assign_driver(
                delivery_id,
                {"user_id": driver.id, "name": driver.name},
            )
            if updated_delivery is None:
                raise DeliveryNotFoundError(delivery_id)
            return Delivery.model_validate(updated_delivery)

    def update_status(
        self,
        delivery_id: str,
        new_status: DeliveryStatus,
        current_user: User,
    ) -> Delivery:
        """Advance delivery progress and synchronize the linked order status."""
        if new_status not in DELIVERY_ORDER_STATUSES:
            raise CheckoutConflictError(
                "This is not a delivery-owned order status."
            )

        with self._transition_lock:
            self._recover_pending_operations()
            delivery_data = self._require_delivery(delivery_id)
            order_data = self.order_service.repository.get_order(
                delivery_data["order_id"]
            )
            self._authorize_operator(order_data, current_user)

            current_delivery_status = delivery_data["status"]
            if new_status not in DELIVERY_TRANSITIONS.get(
                current_delivery_status, set()
            ):
                raise CheckoutConflictError(
                    "Delivery cannot transition from "
                    f"{current_delivery_status} to {new_status}."
                )
            if new_status == "out_for_delivery" and not delivery_data.get(
                "assigned_driver"
            ):
                raise CheckoutConflictError(
                    "A driver must be assigned before dispatch."
                )

            current_order_status = order_data.get("status", "placed")
            if new_status not in ORDER_TRANSITIONS.get(current_order_status, set()):
                raise CheckoutConflictError(
                    f"Order cannot transition from {current_order_status} to {new_status}."
                )

            return self._persist_synchronized_transition(
                delivery_data,
                current_order_status,
                new_status,
                current_user,
            )

    def transition_delivery_status_for_order(
        self, order_id: str, new_status: OrderStatus, current_user: User
    ) -> Order:
        """Advance an order through its associated delivery record."""
        if new_status not in DELIVERY_ORDER_STATUSES:
            raise CheckoutConflictError(
                "This is not a delivery-owned order status."
            )
        order_data = self.order_service.repository.get_order(order_id)
        self._authorize_operator(order_data, current_user)
        delivery_data = self.delivery_repository.get_delivery_for_order(order_id)
        if delivery_data is None:
            raise DeliveryNotFoundError(order_id)
        self.update_status(delivery_data["id"], new_status, current_user)
        return self.order_service.get_order(order_id, current_user)

    def _persist_synchronized_transition(
        self,
        delivery_data: dict,
        current_order_status: str,
        new_status: DeliveryStatus,
        current_user: User,
    ) -> Delivery:
        """Journal and save a status change to both the delivery and its order."""
        delivery_id = delivery_data["id"]
        order_id = delivery_data["order_id"]
        current_delivery_status = delivery_data["status"]

        with self._transition_lock:
            operations = self.operation_store.load()
            operations[delivery_id] = {
                "order_id": order_id,
                "delivery_status_from": current_delivery_status,
                "delivery_status_to": new_status,
                "order_status_from": current_order_status,
                "order_status_to": new_status,
            }
            self.operation_store.save(operations)

            updated_delivery = self.delivery_repository.update_delivery_status(
                delivery_id, new_status
            )
            if updated_delivery is None:
                raise DeliveryNotFoundError(delivery_id)

            self.order_service.apply_status_transition(
                order_id, new_status, current_user
            )
            self._clear_operation(delivery_id)
            return Delivery.model_validate(updated_delivery)

    def _recover_pending_operations(self) -> None:
        """Finish journaled transitions left incomplete by a partial file write."""
        with self._transition_lock:
            operations = self.operation_store.load()
            if not operations:
                return

            for delivery_id, operation in operations.items():
                delivery_data = self._require_delivery(delivery_id)
                delivery_status = delivery_data["status"]
                expected_delivery_status = operation["delivery_status_from"]
                target_delivery_status = operation["delivery_status_to"]
                if delivery_status == expected_delivery_status:
                    updated_delivery = self.delivery_repository.update_delivery_status(
                        delivery_id, target_delivery_status
                    )
                    if updated_delivery is None:
                        raise DeliveryNotFoundError(delivery_id)
                elif delivery_status != target_delivery_status:
                    raise CheckoutConflictError(
                        f"Cannot recover delivery {delivery_id} from "
                        f"{delivery_status}."
                    )

                order_id = operation["order_id"]
                order_data = self.order_service.repository.get_order(order_id)
                order_status = order_data.get("status", "placed")
                expected_order_status = operation["order_status_from"]
                target_order_status = operation["order_status_to"]
                if order_status == expected_order_status:
                    self.order_service.repository.update_order_status(
                        order_id, target_order_status
                    )
                elif order_status != target_order_status:
                    raise CheckoutConflictError(
                        f"Cannot recover order {order_id} from {order_status}."
                    )

            self.operation_store.save({})

    def _clear_operation(self, delivery_id: str) -> None:
        """Remove a completed delivery transition from the recovery journal."""
        operations = self.operation_store.load()
        operations.pop(delivery_id, None)
        self.operation_store.save(operations)

    def _require_delivery(self, delivery_id: str) -> dict:
        """Return a delivery by ID or raise if it does not exist."""
        delivery_data = self.delivery_repository.get_delivery(delivery_id)
        if delivery_data is None:
            raise DeliveryNotFoundError(delivery_id)
        return delivery_data

    def _authorize_operator(self, order_data: dict, current_user: User) -> None:
        """Check that the user can access the restaurant associated with the order."""
        self.order_service.authorize_restaurant_access(
            order_data["restaurant_id"], current_user
        )

    @staticmethod
    def _authorize_customer_order(order_data: dict, current_user: Customer) -> None:
        """Ensure the customer owns the order associated with the delivery."""
        if order_data["customer_id"] != current_user.id:
            raise UserNotAuthorizedError(
                forbidden_action="view another customer's delivery"
            )

    @staticmethod
    def _customer_response(delivery_data: dict) -> CustomerDeliveryResponse:
        """Build the customer-facing delivery response without internal driver data."""
        driver = delivery_data.get("assigned_driver")
        return CustomerDeliveryResponse(
            status=delivery_data["status"],
            delivery_address=delivery_data["delivery_address"],
            driver_name=driver.get("name") if driver else None,
        )
