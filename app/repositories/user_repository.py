"""Repository layer for reading and writing to the user.Json file in the persistence layer"""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path
from typing import Dict, Optional

import jwt
from pydantic import ValidationError

from app.core.config import get_settings
from app.repositories.jsonstore import JsonStore, serialized
from app.repositories.generate_id_method import next_id_in_store
from app.core.exceptions import (
    BadDataInPersistenceLayerError,
    DataPersistenceError,
    ExpiredTokenError,
    InvalidRequestError,
    TokenIsInvalidError,
    UserNameAlreadyTakenError,
    UserNotFoundError,
)
from app.schemas.user_schema import (
    AccountStatusAndRole,
    Customer,
    CustomerCreate,
    Developer,
    DeveloperCreate,
    RestaurantAdmin,
    RestaurantAdminCreate,
    RestaurantOwner,
    RestaurantOwnerCreate,
    DeliveryDriver,
    DeliveryDriverCreate,
    User,
    UserCreate,
    UserLogin,
)


class UserRepository:
    """Repository layer responsible for reading and writing user data"""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = data_dir or get_settings().data_dir
        self.master_file = self.data_dir / "Users.json"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = JsonStore(self.master_file)
        self.users = self.store.load()
        self.jwt_encode_key = get_settings().jwt_encode_key
        self.jwt_lifetime = get_settings().jwt_lifetime


    def get_user_data(self, username: str) -> User:
        """
        get_user_data()
        -------------------

        Description:
            Retrieves the information of a specific user 

        Args: 
            username : string -> Unique username associated with the user's account

        Returns:
            User: A Pydantic model containing the user's account data.

        Raises: 
            UserNotFoundError -> No such user exists in our system
            BadDataInPersistenceLayerError -> the data stored in the persistence layer is incorrect
        """

        try:
            for user_id, data in self.users.items():
                if username == data["username"]:
                    first_character = user_id[0]
                    match first_character:
                        case 'c' | 'u':
                            userdata = Customer.model_validate(data)
                        case 'a':
                            userdata = RestaurantAdmin.model_validate(data)
                        case 'o':
                            userdata = RestaurantOwner.model_validate(data)
                        case 'd':
                            userdata = Developer.model_validate(data)
                        case 's':
                            userdata = DeliveryDriver.model_validate(data)
                        case _:
                            raise UserNotFoundError(username)
                    return userdata

            raise UserNotFoundError(username)
        except ValidationError as exc:
            raise BadDataInPersistenceLayerError(
                str(self.master_file), "Data is in the wrong form"
            ) from exc

    def get_user_data_from_id(self, user_id: str) -> User:
        """
        get_user_data_from_id()
        -----------------------

        Description:
            Retrieves the information of a specific user from their ID

        Args: 
            id : string -> Unique id associated with the user's account

        Returns:
            User: A Pydantic model containing the user's account data.

        Raises: 
            UserNotFoundError -> No such user exists in our system
            BadDataInPersistenceLayerError -> Stored data is in the wrong form
        """

        try:
            if user_id in self.users:
                data = self.users[user_id]
                first_character = user_id[0]
                match first_character:
                    case 'c' | 'u':
                        userdata = Customer.model_validate(data)
                    case 'a':
                        userdata = RestaurantAdmin.model_validate(data)
                    case 'o':
                        userdata = RestaurantOwner.model_validate(data)
                    case 'd':
                        userdata = Developer.model_validate(data)
                    case 's':
                        userdata = DeliveryDriver.model_validate(data)
                    case _:
                        raise UserNotFoundError(user_id)
                return userdata
            raise UserNotFoundError(user_id)
        except ValidationError as exc:
            raise BadDataInPersistenceLayerError(
                str(self.master_file), "Data is in the wrong form"
            ) from exc

    def list_active_delivery_drivers_for_restaurant(
        self, restaurant_id: str
    ) -> list[DeliveryDriver]:
        """Return active delivery drivers assigned to the requested restaurant."""
        self.users = self.store.load()
        try:
            return [
                DeliveryDriver.model_validate(data)
                for user_id, data in self.users.items()
                if user_id.startswith("s")
                and data.get("account_is_active", False)
                and restaurant_id in data.get("assigned_restaurants", [])
            ]
        except ValidationError as exc:
            raise BadDataInPersistenceLayerError(
                str(self.master_file), "Data is in the wrong form"
            ) from exc

    def list_pending_special_users(self) -> list[User]:
        """Return inactive non-customer accounts awaiting approval."""
        self.users = self.store.load()
        return [
            self.get_user_data_from_id(user_id)
            for user_id, data in self.users.items()
            if user_id[:1] in {"a", "o", "d", "s"}
            and data.get("account_is_active") is False
        ]

    def check_login_info(self, login_info: UserLogin, userdata: User) -> bool:
        """
        check_login_info()
        ------------------

        Description:
            checks if the password that the user entered matches the hashed
            password stored in the system for their account

        Args:
            void

        Returns:
            bool -> true if the password matches

        Raises:
            UserAuthenticationError
        """

        # convert password and hash_salt from the userdata back into raw bytes
        salt = base64.b64decode(userdata.hash_salt.encode('utf-8'))
        stored_password = base64.b64decode(userdata.password.encode('utf-8'))

        # hash entered password and see if they are the same
        entered_password = hashlib.pbkdf2_hmac(
            "sha256", login_info.password.encode("utf-8"), salt, 600_000
        )

        # Use compare_digest to prevent timing attacks
        return hmac.compare_digest(stored_password, entered_password)


    def hash_new_password(self, password: str) -> Dict[str, str]:
        """
        hash_new_password()
        -------------------

        Description:
            takes in a password, hashes is and returns the result along with the salt used in the hash

        Args:
            password : string -> the password to be hashed

        Returns: 
            dict -> the hashed_password and salt in the following form
            {
                "password" : "hashed_password stored as string"
                "salt" : "salt stored as string"
            }

        raises:
            None
        """

        salt = os.urandom(16)

        hashed_password = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),  # Convert string to bytes
            salt,
            600_000,  # High iteration count slows down brute-force attacks
        )

        salt_as_string = base64.b64encode(salt).decode('utf-8')
        hashed_password_as_string = base64.b64encode(hashed_password).decode('utf-8')

        return {
            "password": hashed_password_as_string,
            "salt": salt_as_string,
        }

    def generate_web_token(self, user_id: str) -> str:
        """
        generate_web_token()
        -------------------

        Description:
            Creates a new json web token for a specific user
            This token can be used to authenticate a user and verify that they are authorized to do certain actions
            The tokens will expire after 15 minutes

        Args: 
            id : string -> Unique id associated with the user's account

        Returns:
            jwt -> a unique json web token for the user

        Raises: 
            none
        """
        payload = {
            "exp": datetime.now(tz=timezone.utc)
            + timedelta(minutes=self.jwt_lifetime),
            "id": user_id,
        }

        return jwt.encode(payload, self.jwt_encode_key, algorithm="HS512")

    def get_id_from_token(self, token: str) -> str:
        """
        get_id_from_token
        ---------------------

        Description: 
            Decodes JWT and gets the id of the user

        Args:
            token : JWT -> Json Web Token that the user is currently using

        Returns:
            string -> the ID of the user

        Raises: password
            none
        """

        try:
            decoded_token = jwt.decode(
                token,
                self.jwt_encode_key,
                algorithms=["HS512"],
            )["id"]
        except jwt.ExpiredSignatureError as exc:
            raise ExpiredTokenError() from exc
        except jwt.InvalidTokenError as exc:
            raise TokenIsInvalidError() from exc

        return decoded_token

    def get_current_user(self, token: str) -> User:
        """
        get_current_user
        ---------------------

        Description: 
            Gets the userdata that is related to the id in the jwt

        Args:
            token : JWT -> Json Web Token that the user is currently using

        Returns:
            User -> a pydantic model of the user

        Raises: 
            TokenBelongsToUnknownUserError -> no user matched the Id provided by the token
            ExpiredTokenError -> Token is expired
        """

        user_id = self.get_id_from_token(token)
        return self.get_user_data_from_id(user_id)


    def verify_user_account(self, user_id: str) -> AccountStatusAndRole:
        """
        verify_user_account()
        ----------------------

        Description:
            verifies that the token belongs to a specific 

        Args: 
            token : JWT -> Json Web Token that the user is currently using

        Returns:
            AccountStatus -> current status of the account (ACTIVE or DEACTIVATED)

        Raises: 
            BadDataInPersistenceLayerError -> get_user_data_from_id returned the wrong type
            UserNotFoundError -> No such user exists in our system
        """

        userdata = self.get_user_data_from_id(user_id)

        role_statuses = {
            Customer: (
                AccountStatusAndRole.ACTIVE_CUSTOMER,
                AccountStatusAndRole.DEACTIVATED_CUSTOMER,
            ),
            RestaurantOwner: (
                AccountStatusAndRole.ACTIVE_RESTAURANT_OWNER,
                AccountStatusAndRole.DEACTIVATED_RESTAURANT_OWNER,
            ),
            RestaurantAdmin: (
                AccountStatusAndRole.ACTIVE_RESTAURANT_ADMIN,
                AccountStatusAndRole.DEACTIVATED_RESTAURANT_ADMIN,
            ),
            Developer: (
                AccountStatusAndRole.ACTIVE_DEVELOPER,
                AccountStatusAndRole.DEACTIVATED_DEVELLOPER,
            ),
            DeliveryDriver: (
                AccountStatusAndRole.ACTIVE_DELIVERY_DRIVER,
                AccountStatusAndRole.DEACTIVATED_DELIVERY_DRIVER,
            ),
        }
        for user_type, statuses in role_statuses.items():
            if isinstance(userdata, user_type):
                active_status, deactivated_status = statuses
                return (
                    active_status
                    if userdata.account_is_active
                    else deactivated_status
                )

        raise BadDataInPersistenceLayerError(
            str(self.master_file),
            "get_user_data_from_id returned the wrong type",
        )

    @serialized
    def deactivate_user(self, user_id: str, reason_for_deactivation: str = ""):
        """
        deactivate_user
        -------------------

        Description:
            deactivates the user's account

        Args: 
            user_id : string -> id of the user to deactivate
            reason_for_deactivation : string -> optional message explaining why the user's account is being deactivated

        Returns:
            void

        Raises: 
            UserNotFoundError -> no such userr is stored in the system
            BadDataInPersistenceLayerError -> something went wrong while accessing the data related to the user
        """

        self.users = self.store.load()
        try:
            if user_id in self.users:
                self.users[user_id]["account_is_active"] = False
                self.users[user_id]["reason_for_deactivation"] = reason_for_deactivation
            else:
                raise UserNotFoundError
        except Exception as exc:
            raise BadDataInPersistenceLayerError(str(self.master_file)) from exc

        self.store.save(self.users)

    @serialized
    def activate_user(self, user_id: str):
        """
        activate_user
        -------------------

        Description:
            activates the user's account

        Args: 
            user_id : string -> id of the user to activate

        Returns:
            void

        Raises: 
            UserNotFoundError -> no such userr is stored in the system
            BadDataInPersistenceLayerError -> something went wrong while accessing the data related to the user
        """

        self.users = self.store.load()
        try:
            if user_id in self.users:
                self.users[user_id]["account_is_active"] = True
                self.users[user_id]["reason_for_deactivation"] = ""
            else:
                raise UserNotFoundError
        except Exception as exc:
            raise BadDataInPersistenceLayerError(str(self.master_file)) from exc

        self.store.save(self.users)

    @serialized
    def add_new_user(self, new_user: UserCreate) -> User:
        """
        add_new_user
        -------------------

        Description:
            Hashes the password and creates a new entry in the users.json file for the new user's data

        Args: 
            new_user : User -> User object with the new user's information

        Returns:
            User -> the information that got saved to the system

        Raises: 
            DataPersistenceError -> Error while saving the user's data
            InvalidRequestError  -> Data does not belong to a UserCreateObject
            UserNameAlreadyTakenError -> Username is already in use
        """

        self.users = self.store.load()

        for user_id, data in self.users.items():
            if new_user.username == data["username"]:
                raise UserNameAlreadyTakenError()

        data = new_user.model_dump()
        hashed_password_and_salt = self.hash_new_password(new_user.password)
        data["password"] = hashed_password_and_salt["password"]
        data["hash_salt"] = hashed_password_and_salt["salt"]

        if isinstance(new_user, CustomerCreate):
            user_id = next_id_in_store(self.store, "c")
            data.update({
                "id": user_id,
                "account_is_active": True,
                "reason_for_deactivation": "",
                "balance": 99.99,
            })
            created_user = Customer.model_validate(data)
        elif isinstance(new_user, RestaurantOwnerCreate):
            user_id = next_id_in_store(self.store, "o")
            data.update({
                "id": user_id,
                "account_is_active": False,
                "reason_for_deactivation": "Awaiting developer approval",
            })
            created_user = RestaurantOwner.model_validate(data)
        elif isinstance(new_user, RestaurantAdminCreate):
            user_id = next_id_in_store(self.store, "a")
            data.update({
                "id": user_id,
                "account_is_active": False,
                "reason_for_deactivation": "Awaiting approval by a restaurant owner or developer",
            })
            created_user = RestaurantAdmin.model_validate(data)
        elif isinstance(new_user, DeveloperCreate):
            user_id = next_id_in_store(self.store, "d")
            data.update({
                "id": user_id,
                "account_is_active": False,
                "reason_for_deactivation": "Awaiting developer approval",
            })
            created_user = Developer.model_validate(data)
        elif isinstance(new_user, DeliveryDriverCreate):
            user_id = next_id_in_store(self.store, "s")
            data.update({
                "id": user_id,
                "account_is_active": False,
                "reason_for_deactivation": "Awaiting approval by a restaurant owner or developer",
            })
            created_user = DeliveryDriver.model_validate(data)
        else:
            raise InvalidRequestError("data does not sufficiently represent a new user")

        self.users[user_id] = created_user.model_dump()
        self.store.save(self.users)
        return created_user

        
