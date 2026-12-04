import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_order_repository
from app.main import app
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderRepository
from app.schemas.user_schema import DeliveryDriver


@pytest.fixture
def delivery_api(client, isolated_data_dir):
    order_repository = OrderRepository(data_dir=isolated_data_dir)
    app.dependency_overrides[get_order_repository] = lambda: order_repository
    app.dependency_overrides.pop(get_current_user, None)
    return client, order_repository


def make_order(status="ready", customer_id="c01"):
    return {
        "customer_id": customer_id,
        "restaurant_id": "r01",
        "status": status,
        "delivery_address": "213-2532 Shoreline Dr, Lake Country, BC",
        "items": [
            {
                "menu_item_id": "m01",
                "name": "Beef Taco",
                "unit_price": 7.99,
                "quantity": 2,
            }
        ],
        "subtotal": 15.98,
        "total": 15.98,
        "created_at": "2026-12-03T10:00:00+00:00",
    }


def auth_headers(user_repository, user_id):
    return {
        "Authorization": f"Bearer {user_repository.generate_web_token(user_id)}"
    }


def test_delivery_lifecycle_and_customer_tracking(
    delivery_api, isolated_data_dir, isolated_user_repo
):
    client, order_repository = delivery_api
    order = order_repository.create_order(make_order())
    admin_headers = auth_headers(isolated_user_repo, "a01")
    customer_headers = auth_headers(isolated_user_repo, "c01")

    created = client.post(
        f"/orders/{order['id']}/delivery",
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    delivery = created.json()
    assert delivery["status"] == "pending"
    assert delivery["order_id"] == order["id"]
    assert delivery["delivery_address"] == order["delivery_address"]

    listed_deliveries = client.get(
        "/restaurants/r01/deliveries",
        headers=admin_headers,
    )
    assert listed_deliveries.status_code == 200
    assert [item["id"] for item in listed_deliveries.json()] == [delivery["id"]]
    owner_deliveries = client.get(
        "/restaurants/r01/deliveries",
        headers=auth_headers(isolated_user_repo, "o01"),
    )
    assert owner_deliveries.status_code == 200
    assert [item["id"] for item in owner_deliveries.json()] == [delivery["id"]]

    operator_details = client.get(
        f"/deliveries/{delivery['id']}",
        headers=admin_headers,
    )
    assert operator_details.status_code == 200
    assert operator_details.json() == delivery

    duplicate = client.post(
        f"/orders/{order['id']}/delivery",
        headers=admin_headers,
    )
    assert duplicate.status_code == 409

    dispatch_without_driver = client.patch(
        f"/deliveries/{delivery['id']}/status",
        json={"status": "out_for_delivery"},
        headers=admin_headers,
    )
    assert dispatch_without_driver.status_code == 409
    assert DeliveryRepository(data_dir=isolated_data_dir).get_delivery(
        delivery["id"]
    )["status"] == "pending"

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

    driver_identity = client.get(
        "/auth/me",
        headers=auth_headers(isolated_user_repo, driver.id),
    )
    assert driver_identity.status_code == 200
    assert driver_identity.json()["role"] == "delivery_driver"

    available_drivers = client.get(
        "/restaurants/r01/delivery-drivers",
        headers=admin_headers,
    )
    assert available_drivers.status_code == 200
    assert available_drivers.json() == [{"user_id": driver.id, "name": driver.name}]

    assigned = client.patch(
        f"/deliveries/{delivery['id']}/driver",
        json={"driver_id": driver.id},
        headers=admin_headers,
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_driver"]["user_id"] == driver.id

    another_customer = client.get(
        f"/orders/{order['id']}/delivery",
        headers=auth_headers(isolated_user_repo, "c02"),
    )
    assert another_customer.status_code == 403

    customer_tracking = client.get(
        f"/orders/{order['id']}/delivery",
        headers=customer_headers,
    )
    assert customer_tracking.status_code == 200
    assert customer_tracking.json() == {
        "status": "assigned",
        "delivery_address": order["delivery_address"],
        "driver_name": driver.name,
    }

    dispatched = client.patch(
        f"/deliveries/{delivery['id']}/status",
        json={"status": "out_for_delivery"},
        headers=admin_headers,
    )
    assert dispatched.status_code == 200, dispatched.text

    completed = client.patch(
        f"/deliveries/{delivery['id']}/status",
        json={"status": "delivered"},
        headers=admin_headers,
    )
    assert completed.status_code == 200, completed.text

    saved_delivery_repository = DeliveryRepository(data_dir=isolated_data_dir)
    saved_delivery = saved_delivery_repository.get_delivery(delivery["id"])
    saved_order = OrderRepository(data_dir=isolated_data_dir).get_order(order["id"])
    assert saved_delivery["status"] == "delivered"
    assert saved_delivery["order_id"] == order["id"]
    assert (
        saved_delivery_repository.get_delivery_for_order(order["id"])["id"]
        == delivery["id"]
    )
    assert saved_order["status"] == "delivered"


def test_customer_cannot_get_operator_delivery_details(
    delivery_api, isolated_user_repo
):
    client, order_repository = delivery_api
    order = order_repository.create_order(make_order())
    created = client.post(
        f"/orders/{order['id']}/delivery",
        headers=auth_headers(isolated_user_repo, "a01"),
    )
    assert created.status_code == 201, created.text

    with TestClient(app, raise_server_exceptions=False) as response_client:
        response = response_client.get(
            f"/deliveries/{created.json()['id']}",
            headers=auth_headers(isolated_user_repo, "c01"),
        )

    assert response.status_code == 403


def test_other_restaurant_operator_cannot_assign_or_dispatch(
    delivery_api, isolated_data_dir, isolated_user_repo
):
    client, order_repository = delivery_api
    order = order_repository.create_order(make_order())
    admin_headers = auth_headers(isolated_user_repo, "a01")
    other_operator_headers = auth_headers(isolated_user_repo, "o02")
    created = client.post(
        f"/orders/{order['id']}/delivery",
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    delivery_id = created.json()["id"]

    assignment = client.patch(
        f"/deliveries/{delivery_id}/driver",
        json={"driver_id": "s01"},
        headers=other_operator_headers,
    )
    assert assignment.status_code == 403

    dispatch = client.patch(
        f"/deliveries/{delivery_id}/status",
        json={"status": "out_for_delivery"},
        headers=other_operator_headers,
    )
    assert dispatch.status_code == 403
    listed_deliveries = client.get(
        "/restaurants/r01/deliveries",
        headers=other_operator_headers,
    )
    assert listed_deliveries.status_code == 403

    saved_delivery = DeliveryRepository(data_dir=isolated_data_dir).get_delivery(
        delivery_id
    )
    saved_order = order_repository.get_order(order["id"])
    assert saved_delivery["status"] == "pending"
    assert saved_delivery["assigned_driver"] is None
    assert saved_order["status"] == "ready"


def test_delivery_creation_requires_auth_and_a_ready_order(
    delivery_api, isolated_user_repo
):
    client, order_repository = delivery_api
    order = order_repository.create_order(make_order(status="placed"))

    unauthenticated = client.post(f"/orders/{order['id']}/delivery")
    assert unauthenticated.status_code == 401

    not_ready = client.post(
        f"/orders/{order['id']}/delivery",
        headers=auth_headers(isolated_user_repo, "a01"),
    )
    assert not_ready.status_code == 409
    assert order_repository.get_order(order["id"])["status"] == "placed"


def test_invalid_delivery_transition_preserves_order_and_delivery(
    delivery_api, isolated_data_dir, isolated_user_repo
):
    client, order_repository = delivery_api
    order = order_repository.create_order(make_order())
    admin_headers = auth_headers(isolated_user_repo, "a01")
    created = client.post(
        f"/orders/{order['id']}/delivery",
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    delivery_id = created.json()["id"]

    invalid_transition = client.patch(
        f"/deliveries/{delivery_id}/status",
        json={"status": "delivered"},
        headers=admin_headers,
    )

    assert invalid_transition.status_code == 409
    saved_delivery = DeliveryRepository(data_dir=isolated_data_dir).get_delivery(
        delivery_id
    )
    assert saved_delivery["status"] == "pending"
    assert order_repository.get_order(order["id"])["status"] == "ready"
