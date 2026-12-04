"""Checkout orchestration service."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from threading import Lock
from typing import Any, Protocol

from app.core.exceptions import (
    AccountNotActiveError,
    CheckoutConflictError,
    DataPersistenceError,
    DomainError,
    RestaurantNotFoundError,
)
from app.schemas.cart_schema import Cart
from app.schemas.order_schema import Order
from app.services.restaurant_service import RestaurantService


checkout_lock = Lock()


class OrderRepositoryCheckoutInterface(Protocol):
    """Persistence contract needed by CheckoutService."""

    def find_order_for_cart(self, customer_id: str, cart_id: str) -> dict[str, Any] | None:
        """Find an order already saved for this cart."""

    def create_order(self, order_data: dict[str, Any]) -> dict[str, Any]:
        """Persist a newly created order and return the saved record."""


def _to_money(value: float | int | Decimal) -> Decimal:
    """Round monetary values consistently to two decimal places."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CheckoutService:
    """Coordinates customer, cart, menu, order persistence, and cart closure."""

    def __init__(
        self,
        user_service: Any,
        cart_service: Any,
        menu_service: Any,
        order_repository: OrderRepositoryCheckoutInterface,
        restaurant_service: RestaurantService,
    ):
        self.user_service = user_service
        self.cart_service = cart_service
        self.menu_service = menu_service
        self.order_repository = order_repository
        self.restaurant_service = restaurant_service

    def checkout(self, customer_id: str) -> Order:
        """Serialize checkouts within the API process."""
        with checkout_lock:
            return self._checkout(customer_id)

    def _checkout(self, customer_id: str) -> Order:
        """Validate customer, cart, and menu items, save order, then close cart."""
        customer = self.require_active_customer(customer_id)

        #Retrieve active cart and ensure it exists and is not empty (409)
        raw_cart = self.cart_service.repository.get_active_cart(customer_id)
        if raw_cart is None:
            raise CheckoutConflictError(
                "Cannot check out without an active cart.",
                details=f"No active cart found for customer {customer_id}.",
            )
        cart = Cart.model_validate(raw_cart)
        persisted = self.order_repository.find_order_for_cart(customer_id, cart.id)
        if persisted is not None:
            order = Order.model_validate(persisted)
            self._close_cart(cart)
            return order

        if not cart.items:
            raise CheckoutConflictError(
                "Cannot check out an empty cart.",
                details="Add at least one available menu item before checking out.",
            )

        if cart.restaurant_id is None or any(line.restaurant_id != cart.restaurant_id for line in cart.items):
            raise CheckoutConflictError("The cart must contain items from a single restaurant.")
        try:
            restaurant = self.restaurant_service.get_restaurant_details(cart.restaurant_id)
        except RestaurantNotFoundError as exc:
            raise CheckoutConflictError("The restaurant no longer exists.") from exc
        if not restaurant.isOpen:
            raise CheckoutConflictError("The restaurant is closed.")

        # Revalidate every item and calculate totals from the current menu.
        order_items: list[dict[str, Any]] = []
        subtotal_dec = Decimal("0.00")

        for line in cart.items:
            try:
                item = self.menu_service.get_orderable_item(
                    line.restaurant_id, line.menu_item_id
                )
            except DomainError as exc:
                raise CheckoutConflictError(
                    "One or more cart items are unavailable or no longer exist.",
                    details=(
                        f"Item {line.menu_item_id} from restaurant "
                        f"{line.restaurant_id}: {exc.message}"
                    ),
                ) from exc

            if getattr(item, "is_active", True) is False or getattr(item, "is_available", True) is False:
                raise CheckoutConflictError(
                    "One or more cart items are currently unavailable.",
                    details=f"Item {line.menu_item_id} is inactive or unavailable.",
                )

            unit_price_dec = _to_money(item.price)
            line_total_dec = _to_money(unit_price_dec * Decimal(line.quantity))
            subtotal_dec = _to_money(subtotal_dec + line_total_dec)

            order_items.append(
                {
                    "menu_item_id": item.id,
                    "name": item.name,
                    "unit_price": float(unit_price_dec),
                    "quantity": line.quantity,
                }
            )

        delivery_address = self.extract_delivery_address(customer)
        total_dec = subtotal_dec

        order_payload: dict[str, Any] = {
            "customer_id": customer_id,
            "restaurant_id": cart.restaurant_id,
            "restaurant_name": restaurant.name,
            "source_cart_id": cart.id,
            "status": "placed",
            "delivery_address": delivery_address,
            "items": order_items,
            "subtotal": float(subtotal_dec),
            "total": float(total_dec),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        # Charge before saving the order so an insufficient balance cannot create
        # an unpaid order. Restore the balance if order persistence fails.
        self.user_service.charge_customer(customer_id, total_dec)
        try:
            saved_order = self.order_repository.create_order(order_payload)
        except DomainError:
            self.user_service.refund_customer(customer_id, total_dec)
            raise
        except Exception as exc:
            self.user_service.refund_customer(customer_id, total_dec)
            raise DataPersistenceError("Orders.json", access_type="write") from exc

        order = Order.model_validate(saved_order)

        self._close_cart(cart)
        return order

    def _close_cart(self, cart: Cart) -> None:
        """Mark the cart checked out after its order has been persisted."""
        self.cart_service.repository.save_cart({**cart.model_dump(), "status": "checked_out"})

    def require_active_customer(self, customer_id: str) -> Any:
        if hasattr(self.user_service, "require_active"):
            self.user_service.require_active(customer_id)
            return self.user_service.repository.get_user_data_from_id(customer_id)

        customer = self.user_service.get_user_by_id(customer_id)
        if not getattr(customer, "account_is_active", True):
            reason = getattr(customer, "reason_for_deactivation", None) or "Unspecified"
            raise AccountNotActiveError(reason)
        return customer

    @staticmethod
    def extract_delivery_address(customer: Any) -> str:
        address = getattr(customer, "delivery_address", None) or getattr(customer, "address", "")
        if not address:
            raise CheckoutConflictError(
                "Customer delivery address is missing.",
                details="Update your delivery address before placing an order.",
            )
        return str(address)