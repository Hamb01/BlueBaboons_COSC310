"""Schemas for all types of users"""

from enum import Enum
from typing import Dict, List, Any, Optional, Annotated, Literal, Union
from pydantic import BaseModel, Field, StringConstraints, field_validator, ConfigDict, EmailStr
from app.schemas.cart_schema import Cart

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

#############################################################################################################
## Types of users
#############################################################################################################

class User(BaseModel):
    """Base user model with the fields persisted for a user."""

    id: str = Field(..., description="unique Id for the user")
    username: str = Field(..., description="username for the account")
    name: str = Field(..., description="First and Last name of the user")
    email: EmailStr
    password: str = Field(..., description="Hashed password used by the user to sign in")
    hash_salt: str = Field(..., description="Random salt used when hashing password")
    account_is_active: bool = Field(..., description="boolean to reflect if the account is currently allowed to interact with the system")
    reason_for_deactivation: Optional[str] = Field(default=None, description="Brief explanation of why the users access to the system was revoked")


class Customer(User):
    """Class to hold the account information of paying customers who interact with our system"""

    address: str = Field(..., description="street address of the user")
    city: str = Field(..., description="The city that the user lives in")
    province: str = Field(..., description="the Province that the user lives in")
    postal_code: str = Field(..., description="Postal conde for the users primary address")

    balance: float = Field(..., description="In store credit that the customer may use to pay for orders")
    order_history: Optional[Dict[str, Any]] = Field(default=None, description="Dictionary of all previous orders made by this customer")
    cart: Optional[Dict[str, Any]] = Field(default=None, description="Dictionary of all items currently in the cart")

class RestaurantAdmin(User):
    """Class to hold the account information of people who can edit restaurant information"""

    managed_restaurants: List[str] = Field(..., description="the Ids of the restaurant that they have permission to edit")

class RestaurantOwner(RestaurantAdmin):
    """Class to hold the account information of people who create, edit and delete restaurants"""

    owned_restaurants: List[str] = Field(..., description="the Ids of the restaurant that they own")

class Developer(User):
    """Class to hold the account information for code developers. They are at the top of the hierarchy and can edit anything in the system"""

class DeliveryDriver(User):
    """Class to hold the account information for restaurant delivery drivers."""

    assigned_restaurants: List[str] = Field(default_factory=list)


#############################################################################################################
## Authentication Enumeration
#############################################################################################################

class AccountStatusAndRole(Enum):
    """Enumeration to capture the current status of a persons account as well as their current role"""
    ACTIVE_CUSTOMER = 1
    DEACTIVATED_CUSTOMER = 2
    ACTIVE_RESTAURANT_OWNER = 3
    DEACTIVATED_RESTAURANT_OWNER = 4
    ACTIVE_RESTAURANT_ADMIN = 5
    DEACTIVATED_RESTAURANT_ADMIN = 6
    ACTIVE_DEVELOPER = 7
    DEACTIVATED_DEVELLOPER = 8
    ACTIVE_DELIVERY_DRIVER = 9
    DEACTIVATED_DELIVERY_DRIVER = 10

#############################################################################################################
## Schemas for user related requests and responses
#############################################################################################################

class UserLogin(BaseModel):
    """Pydantic model to define the request body for logging into an account"""

    username: str = Field(..., description="Unique user name associated with the user")
    password: int | float | str = Field(..., description="Password associated with the user") # allowing many types because we will ensure it matches later


class OAuth2TokenResponse(BaseModel):
    """Standard OAuth2 token response returned after successful login."""

    access_token: str
    token_type: str = "bearer"


class AuthenticatedUserResponse(BaseModel):
    """Public identity and role for the authenticated user."""

    id: str
    username: str
    name: str
    role: Literal["customer", "owner", "admin", "developer", "delivery_driver"]


class UserResponse(BaseModel):
    """Pydantic Model dictating the response to the create user endpoint"""
    username: str = Field(..., description="username for the account")
    name: str = Field(..., description="First and Last name of the user")
    email: str = Field(..., description="Email that the user used while setting up account")


class CustomerResponse(BaseModel):
    """Pydantic model dictating the form of the return for the get customer endpoints"""

    username: str = Field(..., description="username for the account")
    name: str = Field(..., description="First and Last name of the user")
    email: str = Field(..., description="Email that the user used while setting up account")
    account_is_active: bool = Field(..., description="boolean to reflect if the account is currently allowed to interact with the system")

    address: str = Field(..., description="street address of the user")
    city: str = Field(..., description="The city that the user lives in")
    province: str = Field(..., description="the Province that the user lives in")
    postal_code: str = Field(..., description="Postal conde for the users primary address")

    balance: float = Field(..., description="In store credit that the customer may use to pay for orders")


class RestaurantAdminResponse(UserResponse):
    """Pydantic Model dictating the response to the create user endpoint"""
    managed_restaurants: List[str] = Field(..., description="the Ids of the restaurant that they have permission to edit")


class RestaurantOwnerResponse(RestaurantAdminResponse):
    """Pydantic Model dictating the response to the create user endpoint"""
    owned_restaurants: List[str] = Field(..., description="the Ids of the restaurant that they have permission to edit")
    

class CustomerUpdate(BaseModel):
    """Pydantic model dictating the form of the request body for updating a customer"""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, description="First and Last name of the user")
    email: Optional[EmailStr] = Field(default=None, description="Email that the user used while setting up account")
    address: str = Field(..., description="street address of the user")
    city: str = Field(..., description="The city that the user lives in")
    province: str = Field(..., description="the Province that the user lives in")
    postal_code: str = Field(..., description="Postal code for the users primary address")

    @field_validator("name", "email", "address", "city", "province", "postal_code")
    @classmethod
    def strip_and_require_text(cls, value):
        if value is None:
            raise ValueError("must not be null")
        value = value.strip()
        if not value:
            raise ValueError("must not be empty or whitespace")
        return value

#############################################################################################################
## Schemas for creating new users
#############################################################################################################

class UserCreate(BaseModel):
    """Pydantic model holding all the information required to make a new user"""

    username: str = Field(..., description="username for the account")
    name: str = Field(..., description="First and Last name of the user")
    email: EmailStr
    password: str = Field(..., description="Hashed password used by the user to sign in", min_length=8)

class CustomerCreate(UserCreate):
    """Pydantic model for holdiong the information required to create a new customer"""

    username: NonBlankText = Field(..., description="username for the account")
    name: NonBlankText = Field(..., description="First and Last name of the user")
    address: NonBlankText = Field(..., description="street address of the user")
    city: NonBlankText = Field(..., description="The city that the user lives in")
    province: NonBlankText = Field(..., description="the Province that the user lives in")
    postal_code: NonBlankText = Field(..., description="Postal code for the user's primary address")

class RestaurantAdminCreate(UserCreate):
    """Pydantic model for holdiong the information required to create a new Restaurant Admin"""

    managed_restaurants: List[str] = Field(..., description="the Ids of the restaurant that they have permission to edit")

class RestaurantOwnerCreate(RestaurantAdminCreate):
    """Pydantic model for holdiong the information required to create a new Restaurant Owner"""

    owned_restaurants: List[str] = Field(..., description="the Ids of the restaurant that they own")

class DeveloperCreate(UserCreate):
    """Pydantic model for holdiong the information required to create a new Developer"""

class DeliveryDriverCreate(UserCreate):
    """Pydantic model for creating a delivery driver account."""

    assigned_restaurants: List[str] = Field(default_factory=list)


class RestaurantAdminRegistration(RestaurantAdminCreate):
    model_config = ConfigDict(extra="forbid")

    role: Literal["admin"]


class RestaurantOwnerRegistration(RestaurantOwnerCreate):
    model_config = ConfigDict(extra="forbid")

    role: Literal["owner"]
    managed_restaurants: List[str] = Field(default_factory=list)
    owned_restaurants: List[str] = Field(default_factory=list)


class DeveloperRegistration(DeveloperCreate):
    model_config = ConfigDict(extra="forbid")

    role: Literal["developer"]


class DeliveryDriverRegistration(DeliveryDriverCreate):
    model_config = ConfigDict(extra="forbid")

    role: Literal["delivery_driver"]


SpecialtyAccountCreate = Annotated[
    Union[
        RestaurantAdminRegistration,
        RestaurantOwnerRegistration,
        DeveloperRegistration,
        DeliveryDriverRegistration,
    ],
    Field(discriminator="role"),
]


class SpecialtyAccountResponse(BaseModel):
    """Public identity and approval state for a specialty account."""

    id: str
    username: str
    role: Literal["admin", "owner", "developer", "delivery_driver"]
    account_is_active: bool


class PendingSpecialtyAccount(SpecialtyAccountResponse):
    """Safe, limited view of an inactive specialty account awaiting approval."""

    name: str
    email: str
    restaurant_ids: List[str] = Field(default_factory=list)
