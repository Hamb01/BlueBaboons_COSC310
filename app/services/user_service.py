
"""Business logic for user authentication and authorization."""

from decimal import Decimal
from pydantic import ValidationError
from app.repositories.jsonstore import data_lock, serialized
from app.repositories.user_repository import UserRepository
from app.schemas.user_schema import (
    AccountStatusAndRole,
    CustomerResponse,
    CustomerUpdate,
    CustomerCreate,
    Customer,
    Developer,
    RestaurantAdminResponse,
    RestaurantOwnerResponse,
    RestaurantAdmin,
    RestaurantOwner,
    DeliveryDriver,
    SpecialtyAccountCreate,
    SpecialtyAccountResponse,
    PendingSpecialtyAccount,
    User,
    UserCreate,
    UserResponse,
    UserLogin
)
from app.core.exceptions import (
    AccountNotActiveError,
    InsufficientBalanceError,
    InvalidRequestError,
    ServerError,
    UserAuthenticationError,
    UserNotAuthorizedError,
    UserNotFoundError,
)


class UserService:
    """Service layer containing business logic relating to the users of the system"""

    _balance_lock = data_lock

    def __init__(self, repository: UserRepository):
        self.repository = repository

    def user_login(self, login_info: UserLogin):
        """
        user_login()
        -------------------

        Description:
            service to verify the login information provided by the user

        Args:
            login_info : UserLogin -> username and password for the account
                (defined in pydantic model)

        Returns:
            token: A JSON web token for authenticating future requests.

        Raises:
            UserAuthentificationError -> an incorrect username or password was entered
            BadDataInPersistenceLayerError -> the data stored fo the user is malformed
            AccountNotActiveError   -> the user cannot login because their account has been deactivated
        """

        try:
            actual_user_data = self.repository.get_user_data(login_info.username)
        except UserNotFoundError as exc:
            raise UserAuthenticationError() from exc

        if not self.repository.check_login_info(login_info, actual_user_data):
            raise UserAuthenticationError()

        if not actual_user_data.account_is_active:
            raise AccountNotActiveError(
                actual_user_data.reason_for_deactivation or "Unspecified"
            )

        return self.repository.generate_web_token(actual_user_data.id)

    @serialized
    def update_customer(
        self, id_to_update: str, updated_data: CustomerUpdate, current_user: User
    ) -> CustomerResponse:
        """
        update_customer
        -------------------

        Description:
            updates the information for the selected customer if the user is authorized.
            Only the fields that were sent in the request are changed.

        Args:
            id_to_update : string -> the id of the customer to update
            updated_data : CustomerUpdate -> the fields to change
            current_user : User -> the user who made the request

        Returns:
            CustomerResponse -> the customer's information after the update

        Raises:
            AccountNotActiveError -> the current user's account is not active
            UserNotAuthorizedError -> a customer can only update their own information
            InvalidRequestError -> the id does not belong to a customer
        """
        # Deactivated accounts cannot change anything.
        if not current_user.account_is_active:
            raise AccountNotActiveError(current_user.reason_for_deactivation)

        # A customer may only edit their own information.
        if current_user.id != id_to_update:
            raise UserNotAuthorizedError

        self.repository.users = self.repository.store.load()
        # Make sure the id belongs to a customer (ids starting with 'c'),
        # since only customers have address/city/province/postal_code fields.
        customer_data = self.repository.get_user_data_from_id(id_to_update)
        if not isinstance(customer_data, Customer):
            raise InvalidRequestError(
                "You cannot update non-customer data through the update-customer endpoint"
            )

        changes = updated_data.model_dump(exclude_unset=True)

        if changes:
            self.repository.users[id_to_update].update(changes)
            self.repository.store.save(self.repository.users)
        # An empty body means nothing changed, so we skip the disk write.

        # Re-read the customer so the response reflects what is now stored,
        # then strip it down to the public fields before returning it.
        return self._to_customer_response(
            self.repository.get_user_data_from_id(id_to_update)
        )

    @staticmethod
    def _to_customer_response(customer_data: Customer) -> CustomerResponse:
        """
        _to_customer_response
        -------------------

        Description:
            Converts a stored Customer into the CustomerResponse that is sent
            back to the client. Shared by get_customer and update_customer so
            both endpoints return exactly the same shape.

            A Customer holds private fields (password, hash_salt, cart,
            order_history, ...). Copying across ONLY the public fields below
            means those private fields can never leak into an API response.
            If CustomerResponse gains a new field, add it here once and both
            endpoints pick it up.

            It is a @staticmethod because it doesn't use self; it just turns
            one model into another.

        Args:
            customer_data : Customer -> the full customer record from the repository

        Returns:
            CustomerResponse -> the public view of the customer
        """
        return CustomerResponse(
            username=customer_data.username,
            name=customer_data.name,
            email=customer_data.email,
            account_is_active=customer_data.account_is_active,
            address=customer_data.address,
            city=customer_data.city,
            province=customer_data.province,
            postal_code=customer_data.postal_code,
            balance=customer_data.balance,
        )

    @staticmethod
    def _to_admin_response(
        admin_data: RestaurantAdmin,
    ) -> RestaurantAdminResponse:
        return RestaurantAdminResponse(
            username=admin_data.username,
            name=admin_data.name,
            email=admin_data.email,
            managed_restaurants=admin_data.managed_restaurants,
        )

    @staticmethod
    def _to_owner_response(
        owner_data: RestaurantOwner,
    ) -> RestaurantOwnerResponse:
        return RestaurantOwnerResponse(
            username=owner_data.username,
            name=owner_data.name,
            email=owner_data.email,
            managed_restaurants=owner_data.managed_restaurants,
            owned_restaurants=owner_data.owned_restaurants,
        )

    @staticmethod
    def _to_user_response(user_data: User) -> UserResponse:
        return UserResponse(
            username=user_data.username,
            name=user_data.name,
            email=user_data.email,
        )

    def get_customer(self, id_to_get: str, current_user: User) -> CustomerResponse:
        """
        get_customer
        -------------------

        Description:
            retrives the information for the selected customer if the user is authorized

        Args: 
            id_to_get : string -> the id for the customer whose information you wish to retrieve
            current_user : user -> The data relaetd to the user who made the request

        Returns:
            CustomerResponse -> the information of the customer

        Raises:
            AccountNotActiveError -> The current users account is not active
            UserNotfoundError -> no such user is currently stored in the system
            UserNotAuthorizedError -> the current user cannot view the information
                of the customer (only active admins and the customer in question
                can request this data)
            BadDataInPersistenceLayerError -> the stored data is in the wrong form
        """
        if not current_user.account_is_active:
            raise AccountNotActiveError(current_user.reason_for_deactivation)

        if current_user.id == id_to_get or (
            self.repository.verify_user_account(current_user.id) in (AccountStatusAndRole.ACTIVE_RESTAURANT_ADMIN, AccountStatusAndRole.ACTIVE_DEVELOPER)
        ):
            customer_data = self.repository.get_user_data_from_id(id_to_get)
        else:
            raise UserNotAuthorizedError("view customer information")

        if not isinstance(customer_data, Customer):
            raise InvalidRequestError(
                "You cannot request non-customer data through the get-customer "
                "endpoint"
            )
            
        return self._to_customer_response(customer_data)

    def deactivate_customer(self, id_to_deactivate: str, current_user: User, reason_for_deactivation: str = ""):
        """
        deactivate_customer
        -------------------

        Description:
            method to allow for the deactivationg of a customers account

        Args: 
            id_to_deactivate : string -> the id for the customer who you wish to deactivate
            current_user : user -> The data relaetd to the user who made the request
            reason_to_deactivate : string -> optional description of why you wish to delete your account

        Returns:
            void

        Raises: 
            AccountNotActiveError -> the current user's account has been deactivated
            UserNotAuthorizedError -> the current user is not allowed to do this action
            UserNotFoundError -> no such userr is stored in the system
            BadDataInPersistenceLayerError -> something went wrong while accessing the data related to the user
            DataPersistenceError -> an error occured while saving the changes done to the user
        """
        if not current_user.account_is_active:
            raise AccountNotActiveError(current_user.reason_for_deactivation)
        if not self.repository.verify_user_account(id_to_deactivate) in (AccountStatusAndRole.ACTIVE_CUSTOMER, AccountStatusAndRole.DEACTIVATED_CUSTOMER):
            raise InvalidRequestError("Cannot remove user through cusomer endpoint")
        if current_user.id == id_to_deactivate:
            self.repository.deactivate_user(id_to_deactivate, reason_for_deactivation)
        else:
            current_user_role = self.repository.verify_user_account(current_user.id)
            if current_user_role not in (
                AccountStatusAndRole.ACTIVE_RESTAURANT_ADMIN,
                AccountStatusAndRole.ACTIVE_DEVELOPER,
            ):
                raise UserNotAuthorizedError("deactivate customer")
            self.repository.deactivate_user(id_to_deactivate, reason_for_deactivation)

    def require_active(self, user_id: str) -> bool:
        """
        require_active
        -------------------

        Description:
            checks to see if a particular user's account is active. Meant to be used to limit the abilities of deactivated accounts

        Args: 
            user_id : string -> the unique id of the user that you need to be active

        Returns:
            bool -> true if the user is active 
            (mute point since this function will throw an exception otherwise, but this means that it can be used in a conditioal expression)

        Raises: 
            UserAuthentificationError -> an incorrect username or password was entered
            BadDataInPersistenceLayerError -> the data stored fo the user is malformed
            AccountNotActiveError   -> the user's account has been deactivated
        """

        userdata = self.repository.get_user_data_from_id(user_id)

        if not userdata.account_is_active:
            raise AccountNotActiveError(userdata.reason_for_deactivation or "Unspecified")

        return True

    def charge_customer(
        self, customer_id: str, amount: Decimal, transaction_id: str | None = None
    ) -> None:
        """Subtract an order amount from a customer's persisted balance."""
        if amount < 0:
            raise InvalidRequestError("A customer charge cannot be negative.")
        self._change_customer_balance(customer_id, -amount, transaction_id, "_checkout_charges")

    def reverse_checkout_charge(
        self, customer_id: str, amount: Decimal, transaction_id: str
    ) -> None:
        """Restore a checkout debit and remove its marker in the same write."""
        self._change_customer_balance(
            customer_id, amount, transaction_id, "_checkout_charges", reverse=True
        )

    def refund_customer(
        self,
        customer_id: str,
        amount: Decimal,
        transaction_id: str | None = None,
    ) -> None:
        """Restore a customer charge, optionally making the refund idempotent."""
        if amount < 0:
            raise InvalidRequestError("A customer refund cannot be negative.")
        self._change_customer_balance(
            customer_id,
            amount,
            transaction_id=transaction_id,
        )

    def _change_customer_balance(
        self,
        customer_id: str,
        change: Decimal,
        transaction_id: str | None = None,
        ledger: str = "_refund_transactions",
        *,
        reverse: bool = False,
    ) -> None:
        with self._balance_lock:
            current_users = self.repository.store.load()
            self.repository.users = current_users
            customer = self.repository.get_user_data_from_id(customer_id)
            if not isinstance(customer, Customer):
                raise InvalidRequestError("Only customers have a balance.")

            customer_data = current_users[customer_id]
            transactions = customer_data.get(ledger, {})
            if not isinstance(transactions, dict):
                raise InvalidRequestError("The customer's balance ledger is invalid.")
            if transaction_id is not None:
                if not transaction_id.strip():
                    raise InvalidRequestError("A balance transaction ID cannot be empty.")
                if transaction_id in transactions:
                    expected = -change if reverse else change
                    if Decimal(str(transactions[transaction_id])) != expected:
                        raise InvalidRequestError(
                            "A balance transaction ID cannot be reused for another amount."
                        )
                    if not reverse:
                        return
                elif reverse:
                    return

            current_balance = Decimal(str(customer.balance))
            new_balance = current_balance + change
            if new_balance < 0:
                raise InsufficientBalanceError(
                    required=float(-change),
                    available=float(current_balance),
                )
            if change == 0 and transaction_id is None:
                return

            updated_customer = {
                **customer_data,
                "balance": float(new_balance),
            }
            if transaction_id is not None:
                updated_transactions = dict(transactions)
                if reverse:
                    del updated_transactions[transaction_id]
                else:
                    updated_transactions[transaction_id] = str(change)
                updated_customer[ledger] = updated_transactions
            updated_users = {**current_users, customer_id: updated_customer}
            self.repository.store.save(updated_users)
            self.repository.users = updated_users

    def create_new_customer(self, new_customer: CustomerCreate) -> CustomerResponse :
        """
        create_new_customer
        --------------------

        Description:
            Creates a new customer account

        Args: 
            new_customer : string -> the unique id of the user that you need to be active

        Returns:
            CustomerResponse -> data now stored in the system (minus unneccessary fields)

        Raises: 
            DataPersistenceError -> Error while saving the user's data
            InvalidRequestError  -> Data does not belong to a UserCreateObject
            UserNameAlreadyTakenError -> Username is already in use
        """

        CustomerCreate.model_validate(new_customer)

        try:
            user_data = Customer.model_validate(self.repository.add_new_user(new_customer))
        except ValidationError as exc:
            raise ServerError("Account Creation method returned wrong type")

        return self._to_customer_response(user_data)

    def create_new_user(self, new_user: UserCreate) -> UserResponse:
        """
        create_new_user
        --------------------

        Description:
            Creates a new user account

        Args: 
            new_user : string -> the unique id of the user that you need to be active

        Returns:
            userResponse -> data now stored in the system (minus unneccessary fields)

        Raises: 
            DataPersistenceError -> Error while saving the user's data
            InvalidRequestError  -> Data does not belong to a UserCreateObject
            UserNameAlreadyTakenError -> Username is already in use
        """

        UserCreate.model_validate(new_user)

        try:
            user_data = self.repository.add_new_user(new_user)
        except ValidationError as exc:
            raise ServerError("Account creation returned invalid user data") from exc

        if isinstance(user_data, RestaurantOwner):
            return self._to_owner_response(user_data)
        if isinstance(user_data, RestaurantAdmin):
            return self._to_admin_response(user_data)
        if isinstance(user_data, (Developer, DeliveryDriver)):
            return self._to_user_response(user_data)

        raise ServerError("Account creation returned an unsupported user type")

    def register_special_account(
        self, new_user: SpecialtyAccountCreate
    ) -> SpecialtyAccountResponse:
        """Create a specialty account in the inactive, approval-pending state."""
        try:
            user_data = self.repository.add_new_user(new_user)
        except ValidationError as exc:
            raise ServerError("Account creation returned invalid user data") from exc

        return SpecialtyAccountResponse(
            id=user_data.id,
            username=user_data.username,
            role=new_user.role,
            account_is_active=user_data.account_is_active,
        )

    @staticmethod
    def _require_approver(current_user: User) -> None:
        if not current_user.account_is_active:
            raise AccountNotActiveError(current_user.reason_for_deactivation)
        if not isinstance(current_user, (RestaurantOwner, Developer)):
            raise UserNotAuthorizedError("approve specialty accounts")

    @staticmethod
    def _specialty_role(user_data: User) -> str:
        if isinstance(user_data, RestaurantOwner):
            return "owner"
        if isinstance(user_data, RestaurantAdmin):
            return "admin"
        if isinstance(user_data, Developer):
            return "developer"
        if isinstance(user_data, DeliveryDriver):
            return "delivery_driver"
        raise InvalidRequestError("Customer accounts are not specialty accounts.")

    @staticmethod
    def _specialty_restaurant_ids(user_data: User) -> list[str]:
        if isinstance(user_data, RestaurantOwner):
            return sorted(set(user_data.managed_restaurants + user_data.owned_restaurants))
        if isinstance(user_data, RestaurantAdmin):
            return user_data.managed_restaurants
        if isinstance(user_data, DeliveryDriver):
            return user_data.assigned_restaurants
        return []

    def list_pending_special_accounts(
        self, current_user: User
    ) -> list[PendingSpecialtyAccount]:
        """List pending accounts visible to an active owner or developer."""
        self._require_approver(current_user)
        pending_accounts = []
        owned_restaurants = (
            set(current_user.owned_restaurants)
            if isinstance(current_user, RestaurantOwner)
            else None
        )

        for user_data in self.repository.list_pending_special_users():
            role = self._specialty_role(user_data)
            restaurant_ids = self._specialty_restaurant_ids(user_data)
            if owned_restaurants is not None:
                if (
                    role not in {"admin", "delivery_driver"}
                    or not restaurant_ids
                    or not set(restaurant_ids).issubset(owned_restaurants)
                ):
                    continue
            pending_accounts.append(
                PendingSpecialtyAccount(
                    id=user_data.id,
                    username=user_data.username,
                    name=user_data.name,
                    email=user_data.email,
                    role=role,
                    account_is_active=user_data.account_is_active,
                    restaurant_ids=restaurant_ids,
                )
            )
        return pending_accounts

    def activate_special_account(
        self, user_id: str, current_user: User
    ) -> SpecialtyAccountResponse:
        """Approve a specialty account under developer or restaurant-owner rules."""
        self._require_approver(current_user)
        self.repository.users = self.repository.store.load()
        user_data = self.repository.get_user_data_from_id(user_id)
        role = self._specialty_role(user_data)

        if user_data.account_is_active:
            raise InvalidRequestError("This account is already active.")

        if isinstance(current_user, RestaurantOwner):
            restaurant_ids = set(self._specialty_restaurant_ids(user_data))
            if (
                role not in {"admin", "delivery_driver"}
                or not restaurant_ids
                or not restaurant_ids.issubset(set(current_user.owned_restaurants))
            ):
                raise UserNotAuthorizedError(
                    "approve accounts for restaurants you own"
                )

        self.repository.activate_user(user_id)
        return SpecialtyAccountResponse(
            id=user_data.id,
            username=user_data.username,
            role=role,
            account_is_active=True,
        )
