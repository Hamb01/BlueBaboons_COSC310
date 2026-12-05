"""Dependency wiring for repositories and services used throughout the API."""

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from app.core.exceptions import AccountNotActiveError, UserNotAuthorizedError
from app.repositories.health_repository import HealthRepository
from app.repositories.menu_repository import MenuRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user_schema import Customer, User
from app.services.cart_service import CartRepositoryInterface, CartService
from app.services.checkout_service import CheckoutService
from app.services.delivery_service import DeliveryService
from app.services.health_service import HealthService
from app.services.menu_service import MenuService
from app.services.order_service import OrderService
from app.services.reporting_service import ReportingService
from app.services.restaurant_service import RestaurantService
from app.services.user_service import UserService

# Tell fastapi to expect an Authentication header without auto-rejecting with 422
user_token = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)


def get_health_repository() -> HealthRepository:
    """Build a health repository instance for dependency injection."""
    return HealthRepository()


def get_health_service(
    repository: HealthRepository = Depends(get_health_repository),
) -> HealthService:
    """Provide a health service backed by the repository dependency."""
    return HealthService(repository=repository)


def get_restaurant_repository() -> RestaurantRepository:
    """Build a restaurant repository instance for dependency injection."""
    return RestaurantRepository()


def get_restaurant_service(
    repository: RestaurantRepository = Depends(get_restaurant_repository),
) -> RestaurantService:
    """Provide a restaurant service backed by the repository dependency."""
    return RestaurantService(repository=repository)


def get_menu_repository(
    restaurant_repository: RestaurantRepository = Depends(get_restaurant_repository),
) -> MenuRepository:
    """Provide a menu repository that shares the request restaurant repository."""
    return MenuRepository(restaurant_repository=restaurant_repository)


def get_menu_service(
    repository: MenuRepository = Depends(get_menu_repository),
) -> MenuService:
    """Provide a menu service backed by the repository dependency."""
    return MenuService(repository=repository)


def get_user_repository() -> UserRepository:
    """Build a user repository instance for dependency injection."""
    return UserRepository()


def get_user_service(
    repository: UserRepository = Depends(get_user_repository),
) -> UserService:
    """Provide a user service backed by the repository dependency."""
    return UserService(repository=repository)


def get_current_user(
    token: Optional[str] = Depends(user_token),
    repository: UserRepository = Depends(get_user_repository),
) -> User:
    """Gets the current user from the token."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user = repository.get_current_user(token)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Return the authenticated active user; reject malformed principals."""
    if not isinstance(current_user, User):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not current_user.account_is_active:
        raise AccountNotActiveError(
            current_user.reason_for_deactivation or "Unspecified"
        )
    return current_user


def get_current_active_customer(
    current_user: User = Depends(get_current_active_user),
) -> Customer:
    """Return the authenticated active customer, rejecting other user types."""
    if not isinstance(current_user, Customer):
        raise UserNotAuthorizedError(forbidden_action="customer features")
    return current_user


def get_cart_repository() -> CartRepositoryInterface:
    """Build the cart repository (#95)."""
    from app.repositories.cart_repository import CartRepository  # pylint: disable=import-outside-toplevel,no-name-in-module
    return CartRepository()


def get_cart_service(
    repository: CartRepositoryInterface = Depends(get_cart_repository),
    menu_service: MenuService = Depends(get_menu_service),
) -> CartService:
    """Provide a cart service backed by the cart repository and the menu service."""
    return CartService(repository=repository, menu_service=menu_service)


def get_order_repository() -> OrderRepository:
    """Build an order repository instance for dependency injection."""
    return OrderRepository()


def get_order_service(
    repository: OrderRepository = Depends(get_order_repository),
    user_service: UserService = Depends(get_user_service),
) -> OrderService:
    """Provide an order service backed by order and user services."""
    return OrderService(repository=repository, user_service=user_service)


def get_reporting_service(
    repository: OrderRepository = Depends(get_order_repository),
    restaurant_repository: RestaurantRepository = Depends(
        get_restaurant_repository
    ),
) -> ReportingService:
    """Provide a reporting service backed by the order repository."""
    return ReportingService(
        order_repository=repository,
        restaurant_repository=restaurant_repository,
    )


def get_delivery_service(
    order_service: OrderService = Depends(get_order_service),
) -> DeliveryService:
    """Provide a delivery service backed by the order lifecycle service."""
    return DeliveryService(order_service=order_service)


def get_checkout_service(
    user_service: UserService = Depends(get_user_service),
    cart_service: CartService = Depends(get_cart_service),
    menu_service: MenuService = Depends(get_menu_service),
    order_repository: OrderRepository = Depends(get_order_repository),
    restaurant_service: RestaurantService = Depends(get_restaurant_service),
) -> CheckoutService:
    """Provide a checkout service backed by user, cart, menu, and order dependencies."""
    return CheckoutService(
        user_service=user_service,
        cart_service=cart_service,
        menu_service=menu_service,
        order_repository=order_repository,
        restaurant_service=restaurant_service,
    )
