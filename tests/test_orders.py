"""Order tests."""
import pytest

from app.api.deps import get_current_user, get_order_repository
from app.main import app
from app.repositories.order_repository import OrderRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user_schema import DeliveryDriver, RestaurantAdmin
from app.services.delivery_service import DeliveryService
from app.services.order_service import OrderService
from app.services.user_service import UserService


def make_order(
    customer_id="c01",
    created_at="2026-11-17T10:00:00+00:00",
    restaurant_id="r01",
):
    return {
        "customer_id": customer_id,
        "restaurant_id": restaurant_id,
        "status": "placed",
        "delivery_address": "213-2532 Shoreline Dr, Lake Country, BC",
        "items": [{"menu_item_id": "m01", "name": "Beef Taco", "unit_price": 7.99, "quantity": 2}],
        "subtotal": 15.98,
        "total": 15.98,
        "created_at": created_at,
    }


@pytest.fixture
def order_repo(isolated_data_dir):
    return OrderRepository(data_dir=isolated_data_dir)


@pytest.fixture
def api(client, order_repo):
    app.dependency_overrides[get_order_repository] = lambda: order_repo
    app.dependency_overrides.pop(get_current_user, None)
    return client


def login(user_repo, user_id):
    return {"Authorization": f"Bearer {user_repo.generate_web_token(user_id)}"}


def test_orders_get_ids_and_survive_a_restart(order_repo, isolated_data_dir):
    first = order_repo.create_order(make_order())
    assert first["id"] == "o01"
    assert order_repo.create_order(make_order())["id"] == "o02"

    assert OrderRepository(data_dir=isolated_data_dir).get_order("o01") == first


def test_needs_a_token(api):
    assert api.get("/orders/o01").status_code == 401
    assert api.get("/customers/me/orders").status_code == 401


def test_customer_can_read_legacy_delivery_order_after_reload(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order(customer_id="c01"))
    app.dependency_overrides[get_order_repository] = lambda: OrderRepository(
        order_repo.data_dir
    )

    response = api.get(f"/orders/{created['id']}", headers=login(isolated_user_repo, "c01"))

    assert response.status_code == 200
    assert response.json() == {
        **created,
        "fulfillment_method": "delivery",
        "pickup_address": None,
        "restaurant_name": None,
        "checkout_delivery_address": None,
        "checkout_delivery_address_details": None,
    }


def test_customer_cannot_see_someone_elses_order(api, order_repo, isolated_user_repo):
    created = order_repo.create_order(make_order(customer_id="c01"))

    response = api.get(f"/orders/{created['id']}", headers=login(isolated_user_repo, "c02"))

    assert response.status_code == 403


def test_unknown_order_is_404(api, isolated_user_repo):
    assert api.get("/orders/o99", headers=login(isolated_user_repo, "c01")).status_code == 404


def test_customer_can_change_their_order_address(
    api, order_repo, isolated_data_dir, isolated_user_repo
):
    created = order_repo.create_order(make_order(customer_id="c01"))
    other_order = order_repo.create_order(make_order(customer_id="c01"))
    default_address = isolated_user_repo.get_user_data_from_id("c01").address
    new_address = "42 New Street, Lake Country, BC"

    response = api.patch(
        f"/orders/{created['id']}/delivery-address",
        json={"delivery_address": new_address},
        headers=login(isolated_user_repo, "c01"),
    )

    assert response.status_code == 200
    assert response.json()["delivery_address"] == new_address
    assert api.get(
        f"/orders/{created['id']}", headers=login(isolated_user_repo, "c01")
    ).json()["delivery_address"] == new_address
    assert OrderRepository(data_dir=isolated_data_dir).get_order(
        created["id"]
    )["delivery_address"] == new_address
    assert (
        order_repo.get_order(other_order["id"])["delivery_address"]
        == other_order["delivery_address"]
    )
    assert isolated_user_repo.get_user_data_from_id("c01").address == default_address


def test_invalid_order_address_is_rejected_without_saving(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order(customer_id="c01"))

    response = api.patch(
        f"/orders/{created['id']}/delivery-address",
        json={"delivery_address": "   "},
        headers=login(isolated_user_repo, "c01"),
    )

    assert response.status_code == 422
    assert (
        order_repo.get_order(created["id"])["delivery_address"]
        == created["delivery_address"]
    )


def test_customer_cannot_change_another_customers_order_address(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order(customer_id="c01"))

    response = api.patch(
        f"/orders/{created['id']}/delivery-address",
        json={"delivery_address": "42 New Street, Lake Country, BC"},
        headers=login(isolated_user_repo, "c02"),
    )

    assert response.status_code == 403
    assert (
        order_repo.get_order(created["id"])["delivery_address"]
        == created["delivery_address"]
    )


@pytest.mark.parametrize("status", ["dispatched", "delivered", "cancelled"])
def test_order_address_cannot_change_after_dispatch_or_terminal_status(
    api, order_repo, isolated_user_repo, status
):
    created = order_repo.create_order(make_order(customer_id="c01"))
    created["status"] = status
    order_repo.store.save(order_repo.orders)

    response = api.patch(
        f"/orders/{created['id']}/delivery-address",
        json={"delivery_address": "42 New Street, Lake Country, BC"},
        headers=login(isolated_user_repo, "c01"),
    )

    assert response.status_code == 409
    assert (
        order_repo.get_order(created["id"])["delivery_address"]
        == created["delivery_address"]
    )


def test_my_orders_only_has_mine_newest_first(api, order_repo, isolated_user_repo):
    order_repo.create_order(make_order(created_at="2026-11-01T10:00:00+00:00"))
    order_repo.create_order(make_order(customer_id="c02"))
    order_repo.create_order(make_order(created_at="2026-11-15T10:00:00+00:00"))

    response = api.get("/customers/me/orders", headers=login(isolated_user_repo, "c01"))

    assert [order["id"] for order in response.json()] == ["o03", "o01"]


def test_order_keeps_its_price_after_the_menu_changes(api, order_repo, isolated_user_repo, isolated_menu_service):
    created = order_repo.create_order(make_order(customer_id="c01"))
    isolated_menu_service.update_menu_item(
        "r01",
        "m01",
        {"price": 99.0},
        current_user=RestaurantAdmin(
            id="a01",
            username="admin",
            name="Test Admin",
            email="admin@example.com",
            password="hashed",
            hash_salt="salt",
            account_is_active=True,
            managed_restaurants=["r01", "r02"],
        ),
    )

    order = api.get(f"/orders/{created['id']}", headers=login(isolated_user_repo, "c01")).json()

    assert order["items"][0]["unit_price"] == 7.99
    assert order["total"] == 15.98


def test_restaurant_and_delivery_statuses_persist_and_terminal_orders_reject_updates(
    api, order_repo, isolated_user_repo, isolated_data_dir
):
    created = order_repo.create_order(make_order())
    headers = login(isolated_user_repo, "a01")
    order_id = created["id"]

    for new_status in ("preparing", "ready"):
        response = api.patch(
            f"/orders/{order_id}/status",
            json={"status": new_status},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == new_status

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
    service = DeliveryService(
        order_service=OrderService(repository=order_repo),
        user_repository=isolated_user_repo,
    )
    delivery = service.create_delivery(
        order_id, isolated_user_repo.get_user_data_from_id("a01")
    )
    service.assign_driver(
        delivery.id, driver.id, isolated_user_repo.get_user_data_from_id("a01")
    )

    for new_status in ("out_for_delivery", "delivered"):
        response = api.patch(
            f"/delivery/orders/{order_id}/status",
            json={"status": new_status},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == new_status

    persisted_order = OrderRepository(data_dir=isolated_data_dir).get_order(order_id)
    assert persisted_order["status"] == "delivered"
    assert persisted_order["delivery_address"] == created["delivery_address"]
    assert persisted_order["items"] == created["items"]

    response = api.patch(
        f"/orders/{order_id}/status",
        json={"status": "preparing"},
        headers=headers,
    )
    assert response.status_code == 409
    assert order_repo.get_order(order_id)["status"] == "delivered"


def test_invalid_or_unauthorized_status_updates_do_not_change_order(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order())
    order_id = created["id"]

    invalid_transition = api.patch(
        f"/orders/{order_id}/status",
        json={"status": "ready"},
        headers=login(isolated_user_repo, "a01"),
    )
    assert invalid_transition.status_code == 409

    wrong_workflow = api.patch(
        f"/delivery/orders/{order_id}/status",
        json={"status": "preparing"},
        headers=login(isolated_user_repo, "a01"),
    )
    assert wrong_workflow.status_code == 409

    wrong_owner = api.patch(
        f"/orders/{order_id}/status",
        json={"status": "preparing"},
        headers=login(isolated_user_repo, "o02"),
    )
    assert wrong_owner.status_code == 403

    customer_request = api.patch(
        f"/delivery/orders/{order_id}/status",
        json={"status": "out_for_delivery"},
        headers=login(isolated_user_repo, "c01"),
    )
    assert customer_request.status_code == 403
    assert order_repo.get_order(order_id)["status"] == "placed"


def test_customer_can_cancel_own_placed_order_once(
    api, order_repo, isolated_user_repo, isolated_data_dir
):
    created = order_repo.create_order(make_order())
    headers = login(isolated_user_repo, "c01")
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance

    response = api.post(f"/orders/{created['id']}/cancel", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    refunded_balance = starting_balance + created["total"]
    assert isolated_user_repo.get_user_data_from_id("c01").balance == pytest.approx(
        refunded_balance
    )
    assert isolated_user_repo.store.load()["c01"]["balance"] == pytest.approx(
        refunded_balance
    )
    assert OrderRepository(data_dir=isolated_data_dir).get_order(created["id"])[
        "status"
    ] == "cancelled"
    readable_order = api.get(f"/orders/{created['id']}", headers=headers)
    assert readable_order.status_code == 200
    assert readable_order.json()["id"] == created["id"]
    assert readable_order.json()["delivery_address"] == created["delivery_address"]

    progressed_order = order_repo.create_order(make_order())
    api.patch(
        f"/orders/{progressed_order['id']}/status",
        json={"status": "preparing"},
        headers=login(isolated_user_repo, "a01"),
    )
    progressed_cancel = api.post(
        f"/orders/{progressed_order['id']}/cancel",
        headers=headers,
    )
    assert progressed_cancel.status_code == 409
    assert isolated_user_repo.get_user_data_from_id("c01").balance == pytest.approx(
        refunded_balance
    )
    assert order_repo.get_order(progressed_order["id"])["status"] == "preparing"


def test_retrying_cancellation_does_not_refund_twice(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order())
    headers = login(isolated_user_repo, "c01")
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance

    first_response = api.post(f"/orders/{created['id']}/cancel", headers=headers)
    assert first_response.status_code == 200
    refunded_balance = starting_balance + created["total"]
    assert isolated_user_repo.get_user_data_from_id("c01").balance == pytest.approx(
        refunded_balance
    )

    retry = api.post(f"/orders/{created['id']}/cancel", headers=headers)

    assert retry.status_code == 409
    assert isolated_user_repo.get_user_data_from_id("c01").balance == pytest.approx(
        refunded_balance
    )
    assert order_repo.get_order(created["id"])["status"] == "cancelled"


def test_pending_cancellation_recovers_after_journal_clear_failure(
    order_repo, isolated_user_repo, isolated_data_dir, monkeypatch
):
    created = order_repo.create_order(make_order())
    starting_balance = isolated_user_repo.get_user_data_from_id("c01").balance
    customer = isolated_user_repo.get_user_data_from_id("c01")
    service = OrderService(
        repository=order_repo,
        user_service=UserService(repository=isolated_user_repo),
    )
    save_operation = service.operation_store.save

    def fail_journal_clear(operations):
        if not operations:
            raise OSError("Simulated journal clear failure")
        save_operation(operations)

    monkeypatch.setattr(service.operation_store, "save", fail_journal_clear)

    with pytest.raises(OSError, match="Simulated journal clear failure"):
        service.cancel_order(created["id"], customer)

    refunded_balance = starting_balance + created["total"]
    assert order_repo.get_order(created["id"])["status"] == "cancelled"
    assert UserRepository(data_dir=isolated_data_dir).get_user_data_from_id(
        "c01"
    ).balance == pytest.approx(refunded_balance)

    reloaded_user_repo = UserRepository(data_dir=isolated_data_dir)
    recovered_service = OrderService(
        repository=OrderRepository(data_dir=isolated_data_dir),
        user_service=UserService(repository=reloaded_user_repo),
    )

    assert recovered_service.repository.get_order(created["id"])["status"] == "cancelled"
    assert reloaded_user_repo.get_user_data_from_id("c01").balance == pytest.approx(
        refunded_balance
    )
    assert recovered_service.operation_store.load() == {}


def test_customer_cannot_cancel_another_customers_order(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order(customer_id="c01"))

    response = api.post(
        f"/orders/{created['id']}/cancel",
        headers=login(isolated_user_repo, "c02"),
    )

    assert response.status_code == 403
    assert order_repo.get_order(created["id"])["status"] == "placed"


def test_restaurant_order_access_is_scoped_to_owner_or_admin(
    api, order_repo, isolated_user_repo
):
    created = order_repo.create_order(make_order())

    owner_response = api.get(
        "/restaurants/r01/orders",
        headers=login(isolated_user_repo, "o01"),
    )
    assert owner_response.status_code == 200
    assert [order["id"] for order in owner_response.json()] == [created["id"]]
    assert api.get(
        f"/orders/{created['id']}",
        headers=login(isolated_user_repo, "o01"),
    ).status_code == 200

    wrong_owner_response = api.get(
        "/restaurants/r01/orders",
        headers=login(isolated_user_repo, "o02"),
    )
    assert wrong_owner_response.status_code == 403

    admin_response = api.get(
        "/restaurants/r01/orders",
        headers=login(isolated_user_repo, "a01"),
    )
    assert admin_response.status_code == 200


def test_assigned_driver_can_transition_orders_but_unassigned_driver_cannot(
    api, order_repo, monkeypatch
):
    assigned_driver = DeliveryDriver(
        id="s01",
        username="delivery-driver",
        name="Assigned Driver",
        email="driver@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        assigned_restaurants=["r01"],
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: assigned_driver,
    )
    assigned_order = order_repo.create_order(make_order())
    assigned_response = api.patch(
        f"/orders/{assigned_order['id']}/status",
        json={"status": "preparing"},
    )
    assert assigned_response.status_code == 200

    unassigned_order = order_repo.create_order(make_order(restaurant_id="r02"))
    unassigned_response = api.patch(
        f"/orders/{unassigned_order['id']}/status",
        json={"status": "preparing"},
    )
    assert unassigned_response.status_code == 403
    assert order_repo.get_order(unassigned_order["id"])["status"] == "placed"


def test_legacy_order_without_status_can_advance(api, order_repo, isolated_user_repo):
    legacy_data = make_order()
    legacy_data.pop("status")
    created = order_repo.create_order(legacy_data)

    response = api.patch(
        f"/orders/{created['id']}/status",
        json={"status": "preparing"},
        headers=login(isolated_user_repo, "a01"),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "preparing"
