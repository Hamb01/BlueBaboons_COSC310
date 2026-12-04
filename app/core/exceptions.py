"""Custom domain exceptions used across the application and API layer."""

#########################################################################################################################################
## 
## Each exception is defined as it's own class that will inherit from our
## base exception class "DomainError"
##
## Each Exception will contain the following:
## Status code -> which corresponds to a HTTP status code. THIS IS SET BY THE EXCEPTION HANDLER AND DOES NOT NEED TO BE MANUALLY ADDED
## Error message -> a Brief description of what went wrong (this is required)
## Additional Details -> Anything that you feel pertinent that didn't fit into the error message. This is an optional field
##
## All Exceptions will be automatically routed to the exception handler which will generate a response with the correct status code
## This step is no longewr needed in the routes layer (or elsewhere for that matter)
##
## The Exception Handlers can be found in main.py
##
#########################################################################################################################################


class DomainError(Exception):
    """Base exception for application domain errors."""

    def __init__(self):
        super().__init__()
        self.status_code: int = 500  # default; the exception handler in main.py sets the real code
        self.message = "Unknown error"
        self.details = "Exception never identified in exception handler"

class ServerError(DomainError):
    """Raised when we encounter an internal ServerError"""

    def __init__(self, message: str, details: str = ""):
            super().__init__()
            self.message = message
            self.details = details

###########################################################################################################################################
## Restaurant and menu errors
###########################################################################################################################################

class RestaurantNotFoundError(DomainError):
    """Raised when a requested restaurant does not exist."""

    def __init__(self, restaurant_id: str):
        super().__init__()
        self.message = f"Restaurant with ID {restaurant_id} was not found."
        self.details = ""

class MenuItemNotFoundError(DomainError):
    """Raised when an item does not belong to the requested restaurant."""

    def __init__(self, restaurant_id: str, menu_id: str):
        super().__init__()
        self.message = (
            f"Menu item {menu_id} does not exist inside restaurant {restaurant_id}."
        )
        self.details = ""


class EmptyMenuError(DomainError):
    """Raised when a restaurant has no menu items."""

    def __init__(self, restaurant_id: str, exists: bool = True):
        super().__init__()
        self.message = f"Restaurant with id {restaurant_id} has no menu"

        if exists:
            self.details = "Menu is empty"
        else:
            self.details = "Menu does not exist"

###########################################################################################################################################
## Cart errors
###########################################################################################################################################

class MenuItemUnavailableError(DomainError):
    """Raised when a menu item exists but cannot be ordered right now."""

    def __init__(self, restaurant_id: str, menu_item_id: str):
        super().__init__()
        self.message = f"Menu item {menu_item_id} from restaurant {restaurant_id} is not available."
        self.details = "Unavailable items cannot be added to a cart."


class CartRestaurantConflictError(DomainError):
    """Raised when an item from a second restaurant is added to a cart."""

    def __init__(self, cart_restaurant_id: str, requested_restaurant_id: str):
        super().__init__()
        self.message = "A cart can only contain items from one restaurant."
        self.details = (
            f"Cart has items from {cart_restaurant_id}; "
            f"tried to add an item from {requested_restaurant_id}."
        )


class CartItemNotFoundError(DomainError):
    """Raised when a requested menu item is not in the customer's active cart."""

    def __init__(self, menu_item_id: str):
        super().__init__()
        self.message = f"Menu item {menu_item_id} was not found in the active cart."
        self.details = ""


###########################################################################################################################################
## Order, Checkout and Delivery errors
###########################################################################################################################################

class OrderNotFoundError(DomainError):
    """Raised when a requested order does not exist."""

    def __init__(self, order_id: str):
        super().__init__()
        self.message = f"Order with ID {order_id} was not found."
        self.details = ""

class CheckoutConflictError(DomainError):
    """Raised when checkout can't proceed due to cart state or item availability"""

    def __init__(self, message: str, details: str = ""):
        super().__init__()
        self.message = message
        self.details = details

class DeliveryNotFoundError(DomainError):
    """Raised when a delivery record cannot be found."""

    def __init__(self, delivery_id: str):
        super().__init__()
        self.message = f"Delivery with ID {delivery_id} was not found."
        self.details = ""


class InsufficientBalanceError(DomainError):
    """Raised when a customer's balance cannot cover an order total."""

    def __init__(self, required: float, available: float):
        super().__init__()
        self.message = "Insufficient balance to complete checkout."
        self.details = (
            f"Order total is {required:.2f}; available balance is {available:.2f}."
        )

###########################################################################################################################################
## Persistence Layer Errors
###########################################################################################################################################

class DataPersistenceError(DomainError):
    """Raised when reading or writing persistence files encounters an error."""

    def __init__(self, file_name: str, access_type: str = ""):
        super().__init__()
        self.message = f"Failed to access file {file_name}"

        if access_type:
            self.details = f"{access_type} failed"
        else:
            self.details = ""

class BadDataInPersistenceLayerError(DomainError):
    """Raised when data that already exists in the persistence layer is found to be in the wrong form"""

    def __init__(self, file_name: str, additional_details: str = ""):
        super().__init__()
        self.message = f"File {file_name} contains errors"
        self.details = additional_details

###########################################################################################################################################
## Authentification and authorization errors
###########################################################################################################################################

class UserAuthenticationError(DomainError):
    """Raised when there was an error when authenticating the user"""

    def __init__(self, *args, **kwargs):
        super().__init__()
        self.message = "User Authentification Failed"
        self.details = "Incorrect username or password"

class UserNotAuthorizedError(DomainError):
    """Raised when a User tries to use a feature that they are not allowed to"""

    def __init__(self, forbidden_action: str = ""):
        super().__init__()
        self.message = "User is not Authorized"

        if(forbidden_action):
            self.details = f"You do not have permission to {forbidden_action}"

class UserNotFoundError(DomainError):
    """Raised when a user cannot be found in the system"""

    def __init__(self, username : str):
        super().__init__()
        self.message = f"No user with username {username} exists"

class AccountNotActiveError(DomainError):
    """Raised when a user cannot be found in the system"""

    def __init__(self, reason_for_deactivation : str):
        super().__init__()
        self.message = "Your account has been deactivated"
        self.details = f"Reason for deactivation: {reason_for_deactivation}"

class TokenBelongsToUnknownUserError(DomainError):
    """Raised when a JWT belongs to a user that does not exist"""

    def __init__(self):
        super().__init__()
        self.message = "Token belongs to an unknown user"

class ExpiredTokenError(DomainError):
    """Raised when a JWT is expired"""

    def __init__(self):
        super().__init__()
        self.message = "Token is Expired"

class TokenIsInvalidError(DomainError):
    """Raised when a JWT is invalid"""
    
    def __init__(self):
        super().__init__()
        self.message = "Token is invalid"

class InvalidRequestError(DomainError):
    """Raised when the user makes a bad request"""

    def __init__(self, additional_details: str):
        super().__init__()
        self.message = "Invalid Request"
        self.details = additional_details

class UserNameAlreadyTakenError(DomainError):
    """Raised when you try to create an account with the same username as another user"""

    def __init__(self):
        super().__init__()
        self.message = "User name is already taken"
        self.details = "Please try another username"
