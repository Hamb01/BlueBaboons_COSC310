"""End-to-end customer flow over HTTP: login -> menu -> cart -> checkout -> order.

Nothing is mocked except where the JSON files live (a temp copy of data/),
so every request runs through the real routes, services, repositories and
id generation.
"""
import pytest

from app.api.deps import get_current_user, get_order_repository
from app.main import app
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.user_repository import UserRepository
from app.schemas.order_schema import Order
from app.schemas.user_schema import DeliveryDriver


@pytest.fixture
#User logs in, browses a restaurant's menu, adds an item to the cart
def api(client, isolated_data_dir):
    app.dependency_overrides[get_order_repository] = lambda: OrderRepository(data_dir=isolated_data_dir)
    app.dependency_overrides.pop(get_current_user, None)  # use real login, not the fake admin
    return client

#Customer order flow: login ->menu -> cart -> checkout -> order -> verify order saved to disk``
def test_customer_can_order_from_a_menu(api, isolated_data_dir, isolated_user_repo):
    # 1. Customer logs in
    starting_balance = isolated_user_repo.get_user_data_from_id("c02").balance
    login = api.post(
        "/auth/login",
        data={"username": "UserName2", "password": "superHardPassword1234"},
    )
    assert login.status_code == 200
    auth = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 2. Customer browses a restaurant's menu
    menu = api.get("/restaurants/r01/menu")
    assert menu.status_code == 200
    item = menu.json()[0]

    # 3. Customer adds that item to their cart
    cart = api.post("/cart/items", json={"restaurant_id": "r01", "menu_item_id": item["id"], "quantity": 2}, headers=auth)
    assert cart.status_code == 200
    assert api.get("/cart", headers=auth).json()["items"][0]["quantity"] == 2

    # 4. Customer checks out
    checkout = api.post("/cart/checkout", headers=auth)
    assert checkout.status_code == 200
    order = checkout.json()
    assert order["customer_id"] == "c02"
    assert order["total"] == pytest.approx(item["price"] * 2)
    assert isolated_user_repo.get_user_data_from_id("c02").balance == pytest.approx(
        starting_balance - order["total"]
    )
    assert isolated_user_repo.store.load()["c02"]["balance"] == pytest.approx(
        starting_balance - order["total"]
    )

    # 5. The order can be fetched back, and it was saved to disk
    assert api.get(f"/orders/{order['id']}", headers=auth).json() == order
    persisted = OrderRepository(data_dir=isolated_data_dir).get_order(order["id"])
    assert Order.model_validate(persisted).model_dump() == order


def test_full_customer_order_delivery_and_reporting_workflow(
    api, isolated_user_repo, isolated_data_dir
):
    """Cover the customer-to-reporting workflow using isolated persistence."""
    login = api.post(
        "/auth/login",
        data={"username": "UserName1", "password": "HardPassword1234"},
    )
    assert login.status_code == 200
    customer_headers = {
        "Authorization": f"Bearer {login.json()['access_token']}"
    }
    admin_headers = {
        "Authorization": f"Bearer {isolated_user_repo.generate_web_token('a01')}"
    }
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance
    initial_customer = api.get("/customers/me", headers=customer_headers).json()
    initial_address = initial_customer["address"]

    assert api.post(
        "/cart/items",
        headers=customer_headers,
        json={"restaurant_id": "r01", "menu_item_id": "m01", "quantity": 1},
    ).status_code == 200
    first_checkout = api.post("/checkout", headers=customer_headers)
    assert first_checkout.status_code == 201, first_checkout.text
    cancelled_order = first_checkout.json()
    assert cancelled_order["delivery_address"] == initial_address

    invalid_transition = api.patch(
        f"/orders/{cancelled_order['id']}/status",
        headers=admin_headers,
        json={"status": "out_for_delivery"},
    )
    assert invalid_transition.status_code == 409
    assert (
        OrderRepository(data_dir=isolated_data_dir)
        .get_order(cancelled_order["id"])["status"]
        == "placed"
    )

    cancellation = api.post(
        f"/orders/{cancelled_order['id']}/cancel",
        headers=customer_headers,
    )
    assert cancellation.status_code == 200
    assert cancellation.json()["status"] == "cancelled"
    assert UserRepository(data_dir=isolated_data_dir).get_user_data_from_id(
        "c01"
    ).balance == pytest.approx(starting_balance)

    updated_address = {
        "address": "42 New Street",
        "city": "Lake Country",
        "province": "BC",
        "postal_code": "V4V 1A1",
    }
    address_update = api.patch(
        "/customers/me",
        headers=customer_headers,
        json=updated_address,
    )
    assert address_update.status_code == 200, address_update.text

    cart_add = api.post(
        "/cart/items",
        headers=customer_headers,
        json={"restaurant_id": "r01", "menu_item_id": "m01", "quantity": 2},
    )
    assert cart_add.status_code == 200, cart_add.text
    unavailable = api.patch(
        "/restaurants/r01/menu/m01",
        headers=admin_headers,
        json={"availability": False},
    )
    assert unavailable.status_code == 200, unavailable.text
    rejected_checkout = api.post("/checkout", headers=customer_headers)
    assert rejected_checkout.status_code == 409
    assert api.get("/cart", headers=customer_headers).json()["items"]
    assert len(OrderRepository(data_dir=isolated_data_dir).orders) == 1

    restored_item = api.patch(
        "/restaurants/r01/menu/m01",
        headers=admin_headers,
        json={"availability": True, "price": 12.50},
    )
    assert restored_item.status_code == 200, restored_item.text
    second_checkout = api.post("/checkout", headers=customer_headers)
    assert second_checkout.status_code == 201, second_checkout.text
    delivered_order = second_checkout.json()
    assert delivered_order["delivery_address"] == updated_address["address"]
    assert delivered_order["items"][0]["unit_price"] == 12.50
    assert delivered_order["subtotal"] == 25.00
    assert delivered_order["total"] == 25.00
    assert (
        OrderRepository(data_dir=isolated_data_dir)
        .get_order(cancelled_order["id"])["delivery_address"]
        == initial_address
    )

    invalid_restaurant_transition = api.patch(
        f"/orders/{delivered_order['id']}/status",
        headers=admin_headers,
        json={"status": "delivered"},
    )
    assert invalid_restaurant_transition.status_code == 409
    for status in ("preparing", "ready"):
        response = api.patch(
            f"/orders/{delivered_order['id']}/status",
            headers=admin_headers,
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    delivery_response = api.post(
        f"/orders/{delivered_order['id']}/delivery",
        headers=admin_headers,
    )
    assert delivery_response.status_code == 201, delivery_response.text
    delivery = delivery_response.json()
    assert delivery["delivery_address"] == updated_address["address"]

    driver = DeliveryDriver(
        id="s01",
        username="delivery-driver",
        name="Delivery Driver",
        email="driver@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        assigned_restaurants=["r01"],
    )
    isolated_user_repo.users[driver.id] = driver.model_dump()
    isolated_user_repo.store.save(isolated_user_repo.users)
    assigned_driver = api.patch(
        f"/deliveries/{delivery['id']}/driver",
        headers=admin_headers,
        json={"driver_id": driver.id},
    )
    assert assigned_driver.status_code == 200, assigned_driver.text

    for status in ("out_for_delivery", "delivered"):
        response = api.patch(
            f"/deliveries/{delivery['id']}/status",
            headers=admin_headers,
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    persisted_orders = OrderRepository(data_dir=isolated_data_dir)
    persisted_deliveries = DeliveryRepository(data_dir=isolated_data_dir)
    assert persisted_orders.get_order(cancelled_order["id"])["status"] == "cancelled"
    assert persisted_orders.get_order(delivered_order["id"])["status"] == "delivered"
    assert persisted_deliveries.get_delivery(delivery["id"])["status"] == "delivered"

    report_response = api.get("/reports/orders", headers=admin_headers)
    assert report_response.status_code == 200, report_response.text
    assert report_response.json() == {
        "revenue_by_restaurant": [{"restaurant_id": "r01", "revenue": 25.0}],
        "most_ordered_items": [
            {
                "restaurant_id": "r01",
                "menu_item_id": "m01",
                "name": "Beef Taco",
                "quantity": 2,
            }
        ],
        "order_counts_by_status": [
            {"status": "cancelled", "count": 1},
            {"status": "delivered", "count": 1},
        ],
    }
    assert UserRepository(data_dir=isolated_data_dir).get_user_data_from_id(
        "c01"
    ).balance == pytest.approx(starting_balance - 25.00)
