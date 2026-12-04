"""Checkout endpoint and orchestration tests."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from app.api.deps import (
    get_cart_repository,
    get_cart_service,
    get_checkout_service,
    get_current_user,
    get_menu_repository,
    get_menu_service,
    get_order_repository,
    get_order_service,
    get_user_repository,
    get_user_service,
)
from app.core.exceptions import DataPersistenceError
from app.main import app
from app.repositories.cart_repository import CartRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.user_repository import UserRepository
from app.schemas.cart_schema import CartItemAdd
from app.schemas.order_schema import Order
from app.schemas.restaurant_schema import RestaurantUpdate
from app.schemas.user_schema import RestaurantAdmin
from app.services.cart_service import CartService
from app.services.checkout_service import CheckoutService
from app.services.order_service import OrderService
from app.services.user_service import UserService


ADMIN_USER = RestaurantAdmin(
    id="a01",
    username="admin",
    name="Test Admin",
    email="admin@example.com",
    password="hashed",
    hash_salt="salt",
    account_is_active=True,
    managed_restaurants=["r01", "r02"],
)


def auth_headers(user_repo, user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {user_repo.generate_web_token(user_id)}"}


@pytest.fixture
def isolated_order_repo(isolated_data_dir) -> OrderRepository:
    return OrderRepository(data_dir=isolated_data_dir)


@pytest.fixture
def isolated_cart_service(isolated_cart_repo, isolated_menu_service) -> CartService:
    return CartService(repository=isolated_cart_repo, menu_service=isolated_menu_service)


@pytest.fixture
def isolated_order_service(isolated_order_repo) -> OrderService:
    return OrderService(repository=isolated_order_repo)


@pytest.fixture
def isolated_checkout_service(
    isolated_user_service,
    isolated_cart_service,
    isolated_menu_service,
    isolated_order_repo,
    isolated_restaurant_service,
) -> CheckoutService:
    return CheckoutService(
        user_service=isolated_user_service,
        cart_service=isolated_cart_service,
        menu_service=isolated_menu_service,
        order_repository=isolated_order_repo,
        restaurant_service=isolated_restaurant_service,
    )


@pytest.fixture
def checkout_client(
    client: TestClient,
    isolated_user_repo,
    isolated_user_service,
    isolated_cart_repo,
    isolated_cart_service,
    isolated_menu_repo,
    isolated_menu_service,
    isolated_order_repo,
    isolated_order_service,
    isolated_checkout_service,
) -> TestClient:
    """Wire all services and repositories to the isolated test data directory."""
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides[get_user_repository] = lambda: isolated_user_repo
    app.dependency_overrides[get_user_service] = lambda: isolated_user_service
    app.dependency_overrides[get_cart_repository] = lambda: isolated_cart_repo
    app.dependency_overrides[get_cart_service] = lambda: isolated_cart_service
    app.dependency_overrides[get_menu_repository] = lambda: isolated_menu_repo
    app.dependency_overrides[get_menu_service] = lambda: isolated_menu_service
    app.dependency_overrides[get_order_repository] = lambda: isolated_order_repo
    app.dependency_overrides[get_order_service] = lambda: isolated_order_service
    app.dependency_overrides[get_checkout_service] = lambda: isolated_checkout_service
    return client


@pytest.mark.parametrize("checkout_body", [{}, {"json": {"fulfillment_method": "delivery"}}])
def test_full_checkout_flow_creates_order_and_closes_cart(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_cart_repo,
    isolated_order_repo,
    checkout_body,
):
    """Run the Customer -> Menu -> Cart -> Checkout -> Order flow through the API."""
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance
    login_response = checkout_client.post(
        "/auth/login",
        data={"username": "UserName1", "password": "HardPassword1234"},
    )
    assert login_response.status_code == 200
    headers = {
        "Authorization": f"Bearer {login_response.json()['access_token']}"
    }

    customer_response = checkout_client.get("/customers/me", headers=headers)
    assert customer_response.status_code == 200
    assert customer_response.json()["username"] == "UserName1"

    menu_response = checkout_client.get("/restaurants/r01/menu")
    assert menu_response.status_code == 200
    item = next(menu_item for menu_item in menu_response.json() if menu_item["id"] == "m01")

    cart_response = checkout_client.post(
        "/cart/items",
        headers=headers,
        json={"restaurant_id": "r01", "menu_item_id": "m01", "quantity": 2},
    )
    assert cart_response.status_code == 200
    assert cart_response.json()["items"][0]["menu_item_id"] == item["id"]

    response = checkout_client.post("/checkout", headers=headers, **checkout_body)

    assert response.status_code == 201
    order = response.json()
    expected_total = round(item["price"] * 2, 2)

    assert order["id"] == "o01"
    assert order["customer_id"] == "c01"
    assert order["restaurant_id"] == "r01"
    assert order["status"] == "placed"
    assert order["fulfillment_method"] == "delivery"
    assert order["delivery_address"] == customer_response.json()["address"]
    assert order["checkout_delivery_address"] == order["delivery_address"]
    assert order["pickup_address"] is None
    assert order["items"] == [
        {
            "menu_item_id": "m01",
            "name": item["name"],
            "unit_price": item["price"],
            "quantity": 2,
        }
    ]
    assert order["subtotal"] == expected_total
    assert order["total"] == expected_total
    assert isolated_user_repo.get_user_data_from_id("c01").balance == pytest.approx(
        starting_balance - expected_total
    )
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(
        starting_balance - expected_total
    )
    order_response = checkout_client.get("/orders/o01", headers=headers)
    assert order_response.status_code == 200
    assert order_response.json() == order
    persisted = OrderRepository(isolated_order_repo.data_dir).get_order(order["id"])
    assert Order.model_validate(persisted).model_dump() == order
    assert isolated_cart_repo.get_active_cart("c01") is None


@pytest.mark.parametrize(
    ("path", "status_code"),
    [("/checkout", 201), ("/cart/checkout", 200), ("/orders/checkout", 200)],
)
def test_pickup_requires_no_delivery_address_and_survives_reload(
    checkout_client,
    isolated_user_repo,
    isolated_cart_service,
    isolated_restaurant_service,
    isolated_order_repo,
    path,
    status_code,
):
    """A customer without an address can order pickup from the cart's restaurant."""
    isolated_user_repo.users["c01"]["address"] = "   "
    isolated_user_repo.store.save(isolated_user_repo.users)
    headers = auth_headers(isolated_user_repo, "c01")
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01")
    )

    assert checkout_client.post(
        path, headers=headers, json={"fulfillment_method": "invalid"}
    ).status_code == 422
    assert checkout_client.post(
        path, headers=headers, json={"fulfillment_method": "delivery"}
    ).status_code == 409
    assert isolated_order_repo.store.load() == {}

    response = checkout_client.post(
        path, headers=headers, json={"fulfillment_method": "pickup"}
    )
    assert response.status_code == status_code
    order = response.json()
    assert order["fulfillment_method"] == "pickup"
    assert order["pickup_address"] == isolated_restaurant_service.get_restaurant_details("r01").address
    assert order["delivery_address"] is None

    reloaded_service = OrderService(OrderRepository(isolated_order_repo.data_dir))
    app.dependency_overrides[get_order_service] = lambda: reloaded_service
    order_path = f"/orders/{order['id']}"
    assert checkout_client.get(order_path, headers=headers).json() == order
    assert checkout_client.get("/customers/me/orders", headers=headers).json() == [order]
    assert checkout_client.patch(
        f"{order_path}/delivery-address",
        headers=headers,
        json={"delivery_address": "42 Main Street"},
    ).status_code == 409
    admin_headers = auth_headers(isolated_user_repo, "a01")
    for status in ("preparing", "ready"):
        assert checkout_client.patch(
            f"{order_path}/status", headers=admin_headers, json={"status": status}
        ).status_code == 200
    assert checkout_client.post(
        f"{order_path}/delivery", headers=admin_headers
    ).status_code == 409


def test_checkout_rejects_mixed_restaurants_and_orders_first_cart(
    checkout_client: TestClient,
    isolated_cart_repo,
    isolated_order_repo,
):
    """Test mixed-restaurant rejection and the address"""
    login_response = checkout_client.post(
        "/auth/login",
        data={"username": "UserName1", "password": "HardPassword1234"},
    )
    assert login_response.status_code == 200
    headers = {
        "Authorization": f"Bearer {login_response.json()['access_token']}"
    }
    customer = checkout_client.get("/customers/me", headers=headers).json()
    menus = [
        checkout_client.get("/restaurants/r01/menu"),
        checkout_client.get("/restaurants/r02/menu"),
    ]
    assert all(menu.status_code == 200 for menu in menus)
    first_item = next(item for item in menus[0].json() if item["id"] == "m01")
    second_item = next(item for item in menus[1].json() if item["id"] == "m01")

    assert checkout_client.post(
        "/cart/items",
        headers=headers,
        json={"restaurant_id": "r01", "menu_item_id": first_item["id"]},
    ).status_code == 200
    rejected_add = checkout_client.post(
        "/cart/items",
        headers=headers,
        json={"restaurant_id": "r02", "menu_item_id": second_item["id"]},
    )
    assert rejected_add.status_code == 409

    cart = checkout_client.get("/cart", headers=headers).json()
    assert cart["restaurant_id"] == "r01"
    assert [line["menu_item_id"] for line in cart["items"]] == [first_item["id"]]

    checkout_response = checkout_client.post("/checkout", headers=headers)
    assert checkout_response.status_code == 201
    order = checkout_response.json()
    assert order["customer_id"] == "c01"
    assert order["restaurant_id"] == "r01"
    assert order["delivery_address"] == customer["address"]
    assert [line["menu_item_id"] for line in order["items"]] == [first_item["id"]]
    assert checkout_client.get(
        f"/orders/{order['id']}", headers=headers
    ).json() == order
    assert Order.model_validate(isolated_order_repo.get_order(order["id"])).model_dump() == order
    assert isolated_cart_repo.get_active_cart("c01") is None


def test_checkout_deactivated_customer_returns_403(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_user_service,
):
    """Deactivated customer is rejected with 403."""
    isolated_user_service.deactivate_customer(
        "c01",
        current_user=isolated_user_repo.get_user_data_from_id("c01"),
        reason_for_deactivation="Policy violation",
    )

    response = checkout_client.post("/checkout", headers=auth_headers(isolated_user_repo, "c01"))

    assert response.status_code == 403


def test_checkout_requires_authentication(checkout_client):
    response = checkout_client.post("/checkout")

    assert response.status_code == 401


def test_checkout_without_an_active_cart_returns_409(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_cart_repo,
    isolated_order_repo,
):
    response = checkout_client.post(
        "/checkout", headers=auth_headers(isolated_user_repo, "c01")
    )

    assert response.status_code == 409
    assert isolated_cart_repo.get_active_cart("c01") is None
    assert isolated_order_repo.orders == {}


def test_checkout_empty_cart_returns_409(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_cart_repo,
    isolated_order_repo,
):
    """Checking out with no active cart or an empty cart returns 409."""
    isolated_cart_repo.create_cart("c01")

    response = checkout_client.post("/checkout", headers=auth_headers(isolated_user_repo, "c01"))

    assert response.status_code == 409
    assert isolated_order_repo.orders == {}


def test_checkout_with_insufficient_balance_keeps_cart_and_creates_no_order(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_cart_repo,
    isolated_cart_service,
    isolated_order_repo,
):
    """Insufficient funds reject checkout without charging or modifying the cart."""
    isolated_user_repo.users["c01"]["balance"] = 1.00
    isolated_user_repo.store.save(isolated_user_repo.users)
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01", quantity=1)
    )
    cart_before = isolated_cart_repo.get_active_cart("c01")

    response = checkout_client.post(
        "/checkout", headers=auth_headers(isolated_user_repo, "c01")
    )

    assert response.status_code == 409
    assert "Insufficient balance" in response.json()["message"]
    assert isolated_user_repo.get_user_data_from_id("c01").balance == 1.00
    assert isolated_cart_repo.get_active_cart("c01") == cart_before
    assert isolated_order_repo.orders == {}


@pytest.mark.parametrize(
    ("menu_change", "remove_item"),
    [
        ({"availability": False}, False),
        ({"is_active": False}, False),
        ({}, True),
    ],
    ids=["unavailable", "inactive", "deleted"],
)
def test_checkout_rejects_unavailable_inactive_or_deleted_items(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_menu_service,
    isolated_cart_service,
    isolated_cart_repo,
    isolated_order_repo,
    menu_change,
    remove_item,
):
    """Non-orderable or deleted items return 409 without changing cart or orders."""
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01", quantity=1)
    )
    cart_before = isolated_cart_repo.get_active_cart("c01")
    if remove_item:
        isolated_menu_service.remove_menu_item(
            "r01", "m01", current_user=ADMIN_USER
        )
    else:
        isolated_menu_service.update_menu_item(
            "r01", "m01", menu_change, current_user=ADMIN_USER
        )

    response = checkout_client.post("/checkout", headers=auth_headers(isolated_user_repo, "c01"))

    assert response.status_code == 409
    assert isolated_order_repo.orders == {}
    assert isolated_cart_repo.get_active_cart("c01") == cart_before


def test_checkout_recalculates_when_price_changes_before_checkout(
    checkout_client: TestClient,
    isolated_user_repo,
    isolated_menu_service,
    isolated_cart_service,
):
    """Price change after adding to cart is reflected in the placed order."""
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01", quantity=2)
    )
    isolated_menu_service.update_menu_item(
        "r01",
        "m01",
        {"price": 12.50},
        current_user=ADMIN_USER,
    )

    response = checkout_client.post("/checkout", headers=auth_headers(isolated_user_repo, "c01"))

    assert response.status_code == 201
    order = response.json()
    assert order["items"][0]["unit_price"] == 12.50
    assert order["subtotal"] == 25.00
    assert order["total"] == 25.00


def test_checkout_order_save_failure_returns_500_and_leaves_cart_intact(
    checkout_client: TestClient,
    monkeypatch,
    isolated_user_repo,
    isolated_cart_service,
    isolated_cart_repo,
    isolated_order_repo,
):
    """Simulated order save failure returns 500, stores no order, and keeps cart active."""
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01", quantity=1)
    )
    cart_before = isolated_cart_repo.get_active_cart("c01")

    def boom(_order_data):
        raise OSError("Simulated disk write failure")

    headers = auth_headers(isolated_user_repo, "c01")
    with monkeypatch.context() as write_failure:
        write_failure.setattr(isolated_order_repo, "create_order", boom)
        response = checkout_client.post("/checkout", headers=headers)

    assert response.status_code == 500
    assert isolated_cart_repo.get_active_cart("c01") == cart_before
    assert isolated_order_repo.store.load() == {}
    assert isolated_user_repo.store.load()["c01"]["balance"] == starting_balance

    order = checkout_client.post("/checkout", headers=headers)
    assert order.status_code == 201
    assert len(isolated_order_repo.store.load()) == 1
    assert isolated_cart_repo.get_active_cart("c01") is None
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(
        starting_balance - order.json()["total"]
    )


@pytest.mark.parametrize("interruption", ["debit", "cart_close"])
def test_checkout_recovers_partial_writes_after_reload(
    checkout_client, isolated_user_service, isolated_user_repo, isolated_cart_repo,
    isolated_cart_service, isolated_menu_service, isolated_order_repo,
    isolated_restaurant_service, monkeypatch, interruption,
):
    headers = auth_headers(isolated_user_repo, "c01")
    original_balance = isolated_user_repo.get_user_data_from_id("c01").balance
    cart = isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01", quantity=2)
    )
    save_cart = isolated_cart_repo.save_cart
    charge_customer = isolated_user_service.charge_customer

    def fail_close(record):
        if record["status"] == "checked_out":
            raise OSError("Cart close failed")
        return save_cart(record)

    def interrupt_after_debit(*args):
        charge_customer(*args)
        raise DataPersistenceError("Users.json", "write")

    with monkeypatch.context() as failure:
        if interruption == "cart_close":
            failure.setattr(isolated_cart_repo, "save_cart", fail_close)
        else:
            failure.setattr(isolated_user_service, "charge_customer", interrupt_after_debit)
        assert checkout_client.post("/checkout", headers=headers).status_code == 500

    saved_orders = isolated_order_repo.store.load()
    assert len(saved_orders) == (1 if interruption == "cart_close" else 0)
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(
        original_balance - cart.total
    )
    pending = isolated_cart_repo.get_active_cart("c01")
    assert pending["id"] == cart.id
    assert "_checkout" in pending
    assert checkout_client.delete("/cart", headers=headers).status_code == 409

    isolated_menu_service.remove_menu_item("r01", "m01", current_user=ADMIN_USER)
    assert checkout_client.get("/cart", headers=headers).json() == cart.model_dump()
    data_dir = isolated_order_repo.data_dir
    reloaded_checkout = CheckoutService(
        UserService(UserRepository(data_dir)),
        CartService(CartRepository(data_dir), isolated_menu_service),
        isolated_menu_service,
        OrderRepository(data_dir),
        isolated_restaurant_service,
    )
    app.dependency_overrides[get_checkout_service] = lambda: reloaded_checkout
    response = checkout_client.post(
        "/cart/checkout", headers=headers, json={"fulfillment_method": "pickup"}
    )
    assert response.status_code == 200
    order = response.json()
    assert order["fulfillment_method"] == "delivery"
    assert order["items"][0]["quantity"] == 2
    assert order["total"] == cart.total
    assert order["id"] == "o01"
    assert len(isolated_order_repo.store.load()) == 1
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(
        original_balance - cart.total
    )
    assert isolated_cart_repo.get_active_cart("c01") is None
    assert "_checkout" not in isolated_cart_repo.store.load()[cart.id]
    assert checkout_client.post("/checkout", headers=headers).status_code == 409


def test_checkout_order_save_error_after_commit_keeps_the_charge(
    checkout_client, isolated_user_repo, isolated_cart_repo, isolated_cart_service,
    isolated_order_repo, monkeypatch,
):
    headers = auth_headers(isolated_user_repo, "c01")
    start = isolated_user_repo.get_user_data_from_id("c01").balance
    cart = isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01")
    )
    create_order = isolated_order_repo.create_order

    def fail_after_save(payload):
        create_order(payload)
        raise OSError("Order was saved before the write reported failure")

    monkeypatch.setattr(isolated_order_repo, "create_order", fail_after_save)
    assert checkout_client.post("/checkout", headers=headers).status_code == 201
    assert len(isolated_order_repo.store.load()) == 1
    assert isolated_cart_repo.get_active_cart("c01") is None
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(start - cart.total)


@pytest.mark.parametrize("invalid", ["closed_restaurant", "quantity", "mixed_restaurants"])
def test_checkout_rejects_invalid_cart_before_writes(
    checkout_client, isolated_cart_service, isolated_cart_repo, isolated_order_repo,
    isolated_user_repo, isolated_restaurant_service, invalid,
):
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01")
    )
    cart = isolated_cart_repo.get_active_cart("c01")
    if invalid == "closed_restaurant":
        isolated_restaurant_service.update_restaurant(
            "r01", RestaurantUpdate(isOpen=False), current_user=ADMIN_USER
        )
    else:
        changes = {"quantity": 0} if invalid == "quantity" else {"restaurant_id": "r02"}
        cart["items"][0].update(changes)
        isolated_cart_repo.save_cart(cart)

    users_before = isolated_user_repo.store.load()
    response = checkout_client.post("/checkout", headers=auth_headers(isolated_user_repo, "c01"))
    assert response.status_code == 409
    assert isolated_cart_repo.get_active_cart("c01") == cart
    assert isolated_order_repo.store.load() == {}
    assert isolated_user_repo.store.load() == users_before


def test_order_snapshot_survives_restaurant_menu_and_address_changes(
    checkout_client, isolated_cart_service, isolated_menu_service,
    isolated_restaurant_service, isolated_user_repo, isolated_order_repo,
):
    headers = auth_headers(isolated_user_repo, "c01")
    restaurant = isolated_restaurant_service.get_restaurant_details("r01")
    isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01", quantity=2)
    )
    response = checkout_client.post("/checkout", headers=headers)
    assert response.status_code == 201
    order = response.json()
    assert order["restaurant_id"] == restaurant.id
    assert order["restaurant_name"] == restaurant.name

    isolated_restaurant_service.update_restaurant(
        "r01", RestaurantUpdate(name="Renamed Bistro"), current_user=ADMIN_USER
    )
    isolated_menu_service.update_menu_item(
        "r01", "m01", {"name": "New Taco", "price": 29}, current_user=ADMIN_USER
    )
    isolated_menu_service.remove_menu_item("r01", "m01", current_user=ADMIN_USER)
    updated_profile = checkout_client.patch(
        "/customers/me", headers=headers,
        json={"address": "22 Main St", "city": "Kelowna", "province": "BC", "postal_code": "V1Y 2B3"},
    )
    assert updated_profile.status_code == 200
    reloaded = OrderService(OrderRepository(isolated_order_repo.data_dir))
    app.dependency_overrides[get_order_service] = lambda: reloaded
    order_path = f"/orders/{order['id']}"
    assert checkout_client.get(order_path, headers=headers).json() == order

    edit = checkout_client.patch(
        f"{order_path}/delivery-address",
        headers=headers, json={"delivery_address": "33 Main St"},
    )
    assert edit.status_code == 200
    assert edit.json() == {**order, "delivery_address": "33 Main St"}


def test_concurrent_checkouts_of_same_cart_charge_once(
    checkout_client, isolated_cart_service, isolated_order_repo, isolated_user_repo,
):
    headers = auth_headers(isolated_user_repo, "c01")
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance
    cart = isolated_cart_service.add_item(
        "c01", CartItemAdd(restaurant_id="r01", menu_item_id="m01")
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [
            pool.submit(checkout_client.post, path, headers=headers)
            for path in ("/checkout", "/cart/checkout")
        ]
        assert sorted(request.result().status_code for request in requests) in ([200, 409], [201, 409])

    assert len(isolated_order_repo.store.load()) == 1
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(
        starting_balance - cart.total
    )


def test_new_customer_can_sign_in_move_and_deactivate(checkout_client):
    """The account UI's API flow preserves the delivery address on earlier orders."""
    account = {
        "username": "moving-customer",
        "name": "Moving Customer",
        "email": "moving@example.com",
        "password": "FreshPassword1234",
        "address": "1 First Street",
        "city": "Kelowna",
        "province": "BC",
        "postal_code": "V1Y 2B3",
    }
    invalid = checkout_client.post("/customers", json={**account, "email": "invalid"})
    assert invalid.status_code == 422
    assert checkout_client.post("/customers", json={**account, "city": " "}).status_code == 422
    registered = checkout_client.post("/customers", json=account)
    assert registered.status_code == 201
    assert registered.json()["username"] == account["username"]
    assert "password" not in registered.json()
    duplicate = checkout_client.post("/customers", json=account)
    assert duplicate.status_code == 409
    assert "already taken" in duplicate.json()["message"]

    credentials = {key: account[key] for key in ("username", "password")}
    signed_in = checkout_client.post("/auth/login", data=credentials)
    assert signed_in.status_code == 200
    headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
    profile = checkout_client.get("/customers/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["address"] == account["address"]

    line = {"restaurant_id": "r01", "menu_item_id": "m01", "quantity": 1}
    assert checkout_client.post("/cart/items", headers=headers, json=line).status_code == 200
    before = checkout_client.post("/checkout", headers=headers)
    assert before.status_code == 201
    assert before.json()["delivery_address"] == account["address"]

    updated_address = {
        "address": "2 Second Street", "city": "Calgary",
        "province": "AB", "postal_code": "T2P 1J9",
    }
    original_profile = checkout_client.get("/customers/me", headers=headers).json()
    invalid_update = checkout_client.patch(
        "/customers/me", headers=headers, json={**updated_address, "email": "invalid"},
    )
    assert invalid_update.status_code == 422
    assert checkout_client.get("/customers/me", headers=headers).json() == original_profile
    updated_profile = {**updated_address, "name": "Updated Customer", "email": "updated@example.com"}
    updated = checkout_client.patch("/customers/me", headers=headers, json=updated_profile)
    assert updated.status_code == 200
    assert {key: updated.json()[key] for key in updated_profile} == updated_profile
    assert checkout_client.post("/cart/items", headers=headers, json=line).status_code == 200
    after = checkout_client.post("/checkout", headers=headers)
    assert after.status_code == 201
    orders = checkout_client.get("/customers/me/orders", headers=headers).json()
    addresses = {order["id"]: order["checkout_delivery_address_details"] for order in orders}
    assert addresses == {
        before.json()["id"]: {key: account[key] for key in updated_address},
        after.json()["id"]: updated_address,
    }
    assert after.json()["delivery_address"] == updated_address["address"]

    assert checkout_client.post("/customers/me/deactivate", headers=headers).status_code == 204
    assert checkout_client.get("/customers/me", headers=headers).status_code == 403
    assert checkout_client.post("/auth/login", data=credentials).status_code == 403
