"""API routes for user collection and detail operations."""

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import get_current_active_user, get_user_service
from app.schemas.user_schema import (
    AuthenticatedUserResponse,
    Customer,
    Developer,
    OAuth2TokenResponse,
    PendingSpecialtyAccount,
    RestaurantAdmin,
    RestaurantOwner,
    SpecialtyAccountCreate,
    SpecialtyAccountResponse,
    DeliveryDriver,
    User,
)
from app.services.user_service import UserService

router = APIRouter(tags=["Authentication"])


@router.post(
    "/users/specialty",
    response_model=SpecialtyAccountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Specialty Account",
    description=(
        "Registers an owner, admin, developer, or delivery-driver account. "
        "The account remains inactive until approved."
    ),
    responses={
        status.HTTP_409_CONFLICT: {"description": "Username is already in use"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid account data"},
    },
)
def register_specialty_account(
    new_user: SpecialtyAccountCreate,
    service: UserService = Depends(get_user_service),
) -> SpecialtyAccountResponse:
    """Create an inactive specialty account for approval."""
    return service.register_special_account(new_user)


@router.get(
    "/users/pending-approvals",
    response_model=list[PendingSpecialtyAccount],
    status_code=status.HTTP_200_OK,
    summary="List Pending Specialty Accounts",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {
            "description": "Only owners and developers may view approvals"
        },
    },
)
def list_pending_specialty_accounts(
    current_user: User = Depends(get_current_active_user),
    service: UserService = Depends(get_user_service),
) -> list[PendingSpecialtyAccount]:
    """List pending accounts the current owner or developer may approve."""
    return service.list_pending_special_accounts(current_user)


@router.patch(
    "/users/{user_id}/activate",
    response_model=SpecialtyAccountResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve Specialty Account",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized to approve this account"},
        status.HTTP_404_NOT_FOUND: {"description": "Account not found"},
        status.HTTP_409_CONFLICT: {"description": "Account is already active"},
    },
)
def activate_specialty_account(
    user_id: str,
    current_user: User = Depends(get_current_active_user),
    service: UserService = Depends(get_user_service),
) -> SpecialtyAccountResponse:
    """Approve a pending specialty account."""
    return service.activate_special_account(user_id, current_user)


@router.get("/auth/me", response_model=AuthenticatedUserResponse)
def get_authenticated_user(current_user: User = Depends(get_current_active_user)):
    """Return the authenticated user's public identity and server-resolved role."""
    if isinstance(current_user, Customer):
        role = "customer"
    elif isinstance(current_user, RestaurantOwner):
        role = "owner"
    elif isinstance(current_user, RestaurantAdmin):
        role = "admin"
    elif isinstance(current_user, Developer):
        role = "developer"
    elif isinstance(current_user, DeliveryDriver):
        role = "delivery_driver"
    else:
        raise TypeError(
            f"Unsupported authenticated user type: {type(current_user).__name__}"
        )

    return {
        "id": current_user.id,
        "username": current_user.username,
        "name": current_user.name,
        "role": role,
    }


@router.post("/auth/login", 
    response_model=OAuth2TokenResponse,
    status_code=status.HTTP_200_OK,
        description="Verifies user credentials and returns a json web token" \
        "This token can be passed in the authentication header to authorize future requests",
        responses={
            status.HTTP_401_UNAUTHORIZED: {"description": "Could not Authenticate"},
            status.HTTP_403_FORBIDDEN: {"description": "User account has been deactivated"}
        },
)
def user_login(
    login_info: OAuth2PasswordRequestForm = Depends(),
    service: UserService = Depends(get_user_service),
):
    """
    user_login()
    -------------------

    Description:
        http_endpoint to authenticate the user

    Args:
        login_info : UserLogin -> username and password for the account
            (defined in pydantic model)

    Returns:
        token -> a json web token that can be passed along with future api
            requests to verify that the user is authorized for those actions

    Raises:
        UserAuthentificationError -> an incorrect username or password was entered
        AccountNotActiveError -> the user cannot login because an admin has
            deactivated their account
        BadDataInPersistenceLayerError -> the data retrieved from the
            persistence layer had an error in it
        ValidationEror -> the information passed was in an incorrect form
    """
    return {
        "access_token": service.user_login(login_info),
        "token_type": "bearer",
    }
