"""Order and checkout routes."""

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_checkout_service,
    get_current_active_customer,
    get_current_active_user,
    get_delivery_service,
    get_order_service,
)
from app.schemas.order_schema import (
    CheckoutRequest,
    Order,
    OrderDeliveryAddressUpdate,
    OrderStatusUpdate,
)
from app.services.checkout_service import CheckoutService
from app.services.delivery_service import DeliveryService
from app.services.order_service import OrderService

router = APIRouter(tags=["Orders"])


@router.post(
    "/checkout",
    status_code=status.HTTP_201_CREATED,
    response_model=Order,
    summary="Checkout Active Cart",
    description=(
        "Places an order for delivery to the customer's saved address or for pickup "
        "at the restaurant. Delivery is the default when the body is omitted. "
        "Validates the customer, restaurant and cart, reprices menu items, and "
        "charges the demo balance before saving the order and closing the cart. "
        "Retrying an interrupted checkout resumes the existing attempt."
    ),
    responses={
        status.HTTP_201_CREATED: {"description": "Order created from active cart"},
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Account is deactivated or forbidden"},
        status.HTTP_409_CONFLICT: {
            "description": (
                "Cart is missing/empty, a menu item is unavailable/missing, "
                "the customer's delivery address is missing, or the balance is insufficient"
            )
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Checkout storage failure; retry using the same active cart"
        },
    },
)
def checkout_cart(
    payload: CheckoutRequest | None = None,
    user=Depends(get_current_active_customer),
    service: CheckoutService = Depends(get_checkout_service),
) -> Order:
    """Create an order from the authenticated customer's active cart."""
    return service.checkout(user.id, payload.fulfillment_method if payload else "delivery")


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
    "/restaurants/{restaurant_id}/orders",
    response_model=list[Order],
    status_code=status.HTTP_200_OK,
    summary="List Restaurant Orders",
    description=(
        "Returns orders for a restaurant the authenticated admin, owner, or "
        "assigned delivery driver is allowed to access."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized for this restaurant"},
        status.HTTP_404_NOT_FOUND: {"description": "Restaurant not found"},
    },
)
def list_restaurant_orders(
    restaurant_id: str,
    user=Depends(get_current_active_user),
    service: OrderService = Depends(get_order_service),
) -> list[Order]:
    """List orders belonging to an authorized restaurant."""
    return service.list_orders_for_restaurant(restaurant_id, user)


@router.get(
    "/orders/{order_id}",
    response_model=Order,
    status_code=status.HTTP_200_OK,
    summary="Get Order",
    description=(
        "Returns an order to its customer or to an authorized restaurant user."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized to access this order"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
    },
)
def get_order(
    order_id: str,
    user=Depends(get_current_active_user),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Get one order."""
    return service.get_order(order_id, user)


@router.post(
    "/orders/{order_id}/cancel",
    response_model=Order,
    status_code=status.HTTP_200_OK,
    summary="Cancel Order",
    description="Cancels the authenticated customer's own order while it is placed.",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not the customer who placed this order"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
        status.HTTP_409_CONFLICT: {"description": "Order is no longer eligible for cancellation"},
    },
)
def cancel_order(
    order_id: str,
    user=Depends(get_current_active_customer),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Cancel the authenticated customer's placed order."""
    return service.cancel_order(order_id, user)


@router.patch(
    "/orders/{order_id}/status",
    response_model=Order,
    status_code=status.HTTP_200_OK,
    summary="Update Restaurant Order Status",
    description=(
        "Advances an order through restaurant-owned statuses: preparing and ready."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized for this restaurant"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
        status.HTTP_409_CONFLICT: {"description": "Invalid or terminal-state transition"},
    },
)
def transition_restaurant_order_status(
    order_id: str,
    payload: OrderStatusUpdate,
    user=Depends(get_current_active_user),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Transition an order through a restaurant-owned status."""
    return service.transition_order_status(order_id, payload.status, user)


@router.patch(
    "/delivery/orders/{order_id}/status",
    response_model=Order,
    status_code=status.HTTP_200_OK,
    summary="Update Delivery Order Status",
    description=(
        "Advances an order through delivery-owned statuses: out_for_delivery and "
        "delivered."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized for this restaurant"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
        status.HTTP_409_CONFLICT: {"description": "Invalid or terminal-state transition"},
    },
)
def transition_delivery_order_status(
    order_id: str,
    payload: OrderStatusUpdate,
    user=Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> Order:
    """Transition an order through a delivery-owned status."""
    return service.transition_delivery_status_for_order(order_id, payload.status, user)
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
