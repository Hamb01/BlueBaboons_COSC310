"""Delivery creation, assignment, tracking, and progress routes."""

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_current_active_customer,
    get_current_active_user,
    get_delivery_service,
)
from app.schemas.delivery_schema import (
    CustomerDeliveryResponse,
    Delivery,
    DeliveryDriver,
    DeliveryDriverAssignment,
    DeliveryStatusUpdate,
)
from app.schemas.user_schema import Customer, User
from app.services.delivery_service import DeliveryService

router = APIRouter(tags=["Deliveries"])


@router.post(
    "/orders/{order_id}/delivery",
    response_model=Delivery,
    status_code=status.HTTP_201_CREATED,
    summary="Create Order Delivery",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized for this restaurant"},
        status.HTTP_404_NOT_FOUND: {"description": "Order not found"},
        status.HTTP_409_CONFLICT: {
            "description": "Order is not ready or already has an active delivery"
        },
    },
)
def create_order_delivery(
    order_id: str,
    user: User = Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Create a delivery for an authorized restaurant's ready order."""
    return service.create_delivery(order_id, user)


@router.get(
    "/deliveries/{delivery_id}",
    response_model=Delivery,
    status_code=status.HTTP_200_OK,
    summary="Get Delivery",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized to view this delivery"},
        status.HTTP_404_NOT_FOUND: {"description": "Delivery not found"},
    },
)
def get_delivery(
    delivery_id: str,
    user: User = Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Return full delivery details to an authorized restaurant operator."""
    return service.get_delivery(delivery_id, user)


@router.get(
    "/restaurants/{restaurant_id}/deliveries",
    response_model=list[Delivery],
    status_code=status.HTTP_200_OK,
    summary="List Restaurant Deliveries",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized for this restaurant"},
        status.HTTP_404_NOT_FOUND: {"description": "Restaurant not found"},
    },
)
def list_restaurant_deliveries(
    restaurant_id: str,
    user: User = Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> list[Delivery]:
    """Return delivery records for an authorized restaurant operator."""
    return service.list_restaurant_deliveries(restaurant_id, user)


@router.get(
    "/restaurants/{restaurant_id}/delivery-drivers",
    response_model=list[DeliveryDriver],
    status_code=status.HTTP_200_OK,
    summary="List Restaurant Delivery Drivers",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized for this restaurant"},
        status.HTTP_404_NOT_FOUND: {"description": "Restaurant not found"},
    },
)
def list_restaurant_delivery_drivers(
    restaurant_id: str,
    user: User = Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> list[DeliveryDriver]:
    """Return active support staff assigned to an authorized restaurant."""
    return service.list_restaurant_drivers(restaurant_id, user)


@router.get(
    "/orders/{order_id}/delivery",
    response_model=CustomerDeliveryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get My Order Delivery",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in as a customer"},
        status.HTTP_403_FORBIDDEN: {"description": "Not the customer who placed this order"},
        status.HTTP_404_NOT_FOUND: {"description": "Order or delivery not found"},
    },
)
def get_customer_order_delivery(
    order_id: str,
    user: Customer = Depends(get_current_active_customer),
    service: DeliveryService = Depends(get_delivery_service),
) -> CustomerDeliveryResponse:
    """Return delivery progress to the customer who placed the order."""
    return service.get_customer_delivery(order_id, user)


@router.patch(
    "/deliveries/{delivery_id}/driver",
    response_model=Delivery,
    status_code=status.HTTP_200_OK,
    summary="Assign Delivery Driver",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized to assign this driver"},
        status.HTTP_404_NOT_FOUND: {"description": "Delivery or driver not found"},
        status.HTTP_409_CONFLICT: {"description": "Delivery has already been dispatched"},
    },
)
def assign_delivery_driver(
    delivery_id: str,
    payload: DeliveryDriverAssignment,
    user: User = Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Assign a restaurant-authorized support staff member to a delivery."""
    return service.assign_driver(delivery_id, payload.driver_id, user)


@router.patch(
    "/deliveries/{delivery_id}/status",
    response_model=Delivery,
    status_code=status.HTTP_200_OK,
    summary="Update Delivery Status",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized to update this delivery"},
        status.HTTP_404_NOT_FOUND: {"description": "Delivery or order not found"},
        status.HTTP_409_CONFLICT: {"description": "Invalid delivery status transition"},
    },
)
def update_delivery_status(
    delivery_id: str,
    payload: DeliveryStatusUpdate,
    user: User = Depends(get_current_active_user),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Advance delivery progress and synchronize its order status."""
    return service.update_status(delivery_id, payload.status, user)
