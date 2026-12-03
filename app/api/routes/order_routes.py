"""Order and checkout routes."""

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_checkout_service,
    get_current_active_customer,
    get_order_service,
)
from app.schemas.order_schema import Order, OrderDeliveryAddressUpdate
from app.services.checkout_service import CheckoutService
from app.services.order_service import OrderService

router = APIRouter(tags=["Orders"])


@router.post(
    "/checkout",
    status_code=status.HTTP_201_CREATED,
    response_model=Order,
    summary="Checkout Active Cart",
    description=(
        "Validates the customer and active cart, revalidates menu items and prices, "
        "checks and deducts the customer's balance, persists a new order, and "
        "closes/clears the cart only after saving succeeds."
    ),
    responses={
        status.HTTP_201_CREATED: {"description": "Order created from active cart"},
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Account is deactivated or forbidden"},
        status.HTTP_409_CONFLICT: {
            "description": (
                "Cart is missing/empty, a menu item is unavailable/missing, "
                "or the customer has insufficient balance"
            )
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Failed to persist order; cart remains unchanged"
        },
    },
)
def checkout_cart(
    user=Depends(get_current_active_customer),
    service: CheckoutService = Depends(get_checkout_service),
) -> Order:
    """Create an order from the authenticated customer's active cart."""
    return service.checkout(user.id)


@router.get(
    "/customers/me/orders",
    response_model=list[Order],
    status_code=status.HTTP_200_OK,
    summary="List My Orders",
    description="Returns a list of all orders that the current user has ever placed",
    responses={status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"}},
)
def list_my_orders(
    user=Depends(get_current_active_customer),
    service: OrderService = Depends(get_order_service),
) -> list[Order]:
    """List my orders."""
    return service.list_my_orders(user)


@router.get(
    "/orders/{order_id}",
    response_model=Order,
    status_code=status.HTTP_200_OK,
    summary="Get Order",
    description="Returns a specific order (keyed by unique order ID)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "This is another customer's order"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
    },
)
def get_order(
    order_id: str,
    user=Depends(get_current_active_customer),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Get one order."""
    return service.get_order(order_id, user)


@router.patch(
    "/orders/{order_id}/delivery-address",
    response_model=Order,
    status_code=status.HTTP_200_OK,
    summary="Change Order Delivery Address",
    description=(
        "Changes the delivery address on the authenticated customer's order "
        "while it is still placed and has not been dispatched."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "This is another customer's order"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
        status.HTTP_409_CONFLICT: {
            "description": "The order has been dispatched or is in a terminal state"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Delivery address is missing or invalid"
        },
    },
)
def update_order_delivery_address(
    order_id: str,
    payload: OrderDeliveryAddressUpdate,
    user=Depends(get_current_active_customer),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Update an eligible order's delivery address."""
    return service.update_delivery_address(order_id, payload.delivery_address, user)