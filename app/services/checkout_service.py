"""Checkout orchestration service."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from app.core.exceptions import (
    AccountNotActiveError,
    CheckoutConflictError,
    DataPersistenceError,
    DomainError,
    InsufficientBalanceError,
    InvalidRequestError,
)
from app.repositories.jsonstore import serialized
from app.repositories.order_repository import OrderRepository
from app.schemas.cart_schema import Cart, CartItem
from app.schemas.order_schema import FulfillmentMethod, Order
from app.schemas.user_schema import Customer
from app.services.cart_service import CartService
from app.services.menu_service import MenuService
from app.services.restaurant_service import RestaurantService
from app.services.user_service import UserService


def _to_money(value: float | int | Decimal) -> Decimal:
    """Round monetary values consistently to two decimal places."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CheckoutService:
    """Coordinates customer, cart, menu, order persistence, and cart closure."""

    def __init__(
        self,
        user_service: UserService,
        cart_service: CartService,
        menu_service: MenuService,
        order_repository: OrderRepository,
        restaurant_service: RestaurantService,
    ):
        self.user_service = user_service
        self.cart_service = cart_service
        self.menu_service = menu_service
        self.order_repository = order_repository
        self.restaurant_service = restaurant_service

    @serialized
    def checkout(
        self, customer_id: str, fulfillment_method: FulfillmentMethod = "delivery"
    ) -> Order:
        """Resume a pending checkout or validate and record a new attempt."""
        customer = self.require_active_customer(customer_id)

        raw_cart = self.cart_service.repository.get_active_cart(customer_id)
        if raw_cart is None:
            raise CheckoutConflictError(
                "Cannot check out without an active cart.",
                details=f"No active cart found for customer {customer_id}.",
            )
        if "_checkout" in raw_cart:
            return self._finish_checkout(raw_cart)

        try:
            cart = Cart.model_validate(raw_cart, strict=True)
        except ValidationError as exc:
            raise CheckoutConflictError("The cart contains invalid items or quantities.") from exc
        if not cart.items:
            raise CheckoutConflictError(
                "Cannot check out an empty cart.",
                details="Add at least one available menu item before checking out.",
            )
        if cart.restaurant_id is None or any(
            item.restaurant_id != cart.restaurant_id for item in cart.items
        ):
            raise CheckoutConflictError("All cart items must belong to one restaurant.")

        order_data = self._snapshot_order(
            cart.items, cart.restaurant_id, customer, fulfillment_method
        )
        amount = Decimal(str(order_data["total"]))
        if Decimal(str(customer.balance)) < amount:
            raise InsufficientBalanceError(required=float(amount), available=customer.balance)
        pending_cart = {
            **raw_cart,
            "_checkout": {"id": uuid4().hex, "order": order_data},
        }
        self._save_cart(pending_cart)
        return self._finish_checkout(pending_cart)

    def _snapshot_order(
        self,
        items: list[CartItem],
        restaurant_id: str,
        customer: Customer,
        fulfillment_method: FulfillmentMethod,
    ) -> dict[str, Any]:
        restaurant_repo = self.restaurant_service.repository
        restaurant_repo.restaurants = restaurant_repo.store.load()
        restaurant = self.restaurant_service.get_restaurant_details(restaurant_id)
        if not restaurant.isOpen:
            raise CheckoutConflictError("The restaurant is closed.")

        delivery_address = None
        delivery_details = None
        pickup_address = None
        if fulfillment_method == "pickup":
            pickup_address = restaurant.address
        else:
            delivery_address = self.extract_delivery_address(customer)
            delivery_details = {
                "address": delivery_address,
                "city": customer.city,
                "province": customer.province,
                "postal_code": customer.postal_code,
            }

        order_items: list[dict[str, Any]] = []
        subtotal_dec = Decimal("0.00")

        for line in items:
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

            unit_price_dec = _to_money(item.price)
            subtotal_dec += unit_price_dec * line.quantity

            order_items.append(
                {
                    "menu_item_id": item.id,
                    "name": item.name,
                    "unit_price": float(unit_price_dec),
                    "quantity": line.quantity,
                }
            )

        return {
            "customer_id": customer.id,
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "status": "placed",
            "fulfillment_method": fulfillment_method,
            "delivery_address": delivery_address,
            "checkout_delivery_address": delivery_address,
            "checkout_delivery_address_details": delivery_details,
            "pickup_address": pickup_address,
            "items": order_items,
            "subtotal": float(subtotal_dec),
            "total": float(subtotal_dec),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

    def _finish_checkout(self, pending_cart: dict[str, Any]) -> Order:
        cart = dict(pending_cart)
        attempt = cart.pop("_checkout")
        checkout_id = attempt["id"]
        order = self.order_repository.find_checkout_order(checkout_id)
        if order is None:
            payload = attempt["order"]
            customer_id = cart["customer_id"]
            amount = Decimal(str(payload["total"]))
            try:
                self.user_service.charge_customer(customer_id, amount, checkout_id)
            except InsufficientBalanceError:
                self._save_cart(cart)
                raise
            try:
                order = self.order_repository.create_order({**payload, "_checkout_id": checkout_id})
            except (DomainError, OSError) as exc:
                # Confirm the outcome on disk before reversing a debit.
                order = self.order_repository.find_checkout_order(checkout_id)
                if order is None:
                    self.user_service.reverse_checkout_charge(customer_id, amount, checkout_id)
                    self._save_cart(cart)
                    raise DataPersistenceError("Orders.json", access_type="write") from exc

        try:
            self._save_cart({**cart, "status": "checked_out"})
        except DataPersistenceError:
            if self.cart_service.repository.get_active_cart(cart["customer_id"]) is not None:
                raise
        return Order.model_validate(order)

    def _save_cart(self, cart: dict[str, Any]) -> None:
        try:
            self.cart_service.repository.save_cart(cart)
        except OSError as exc:
            raise DataPersistenceError("Carts.json", access_type="write") from exc

    def require_active_customer(self, customer_id: str) -> Customer:
        """Reload the account and verify that the customer can check out."""
        repository = self.user_service.repository
        repository.users = repository.store.load()
        customer = repository.get_user_data_from_id(customer_id)
        if not isinstance(customer, Customer):
            raise InvalidRequestError("Only customers can check out.")
        if not customer.account_is_active:
            reason = customer.reason_for_deactivation or "Unspecified"
            raise AccountNotActiveError(reason)
        return customer

    @staticmethod
    def extract_delivery_address(customer: Customer) -> str:
        """Return the customer's saved street address for delivery."""
        address = customer.address.strip()
        if not address:
            raise CheckoutConflictError(
                "Customer delivery address is missing.",
                details="Update your delivery address before placing an order.",
            )
        return address
