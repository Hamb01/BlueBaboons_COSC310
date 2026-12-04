from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, RLock, local

import pytest

from app.core.exceptions import CheckoutConflictError, DataPersistenceError
from app.repositories.order_repository import OrderRepository
from app.schemas.user_schema import DeliveryDriver, RestaurantAdmin
from app.services.delivery_service import DeliveryService
from app.services.order_service import OrderService


class TrackingRLock:
    def __init__(self):
        self._lock = RLock()
        self._state = local()

    def __enter__(self):
        self._lock.acquire()
        self._state.depth = getattr(self._state, "depth", 0) + 1
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self._state.depth -= 1
        self._lock.release()

    @property
    def held_by_current_thread(self):
        return getattr(self._state, "depth", 0) > 0


@pytest.fixture
def assigned_delivery(empty_isolated_data_dir):
    order_repository = OrderRepository(data_dir=empty_isolated_data_dir)
    service = DeliveryService(
        order_service=OrderService(repository=order_repository)
    )
    admin = RestaurantAdmin(
        id="a01",
        username="admin",
        name="Test Admin",
        email="admin@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        managed_restaurants=["r01"],
    )
    order = order_repository.create_order(
        {
            "customer_id": "c01",
            "restaurant_id": "r01",
            "status": "ready",
            "delivery_address": "42 New Street",
            "items": [],
            "subtotal": 0,
            "total": 0,
            "created_at": "2026-12-03T00:00:00+00:00",
        }
    )
    delivery = service.create_delivery(order["id"], admin)
    current_driver = DeliveryDriver(
        id="s01",
        username="current-driver",
        name="Current Driver",
        email="current@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        assigned_restaurants=["r01"],
    )
    service.delivery_repository.assign_driver(
        delivery.id,
        {"user_id": current_driver.id, "name": current_driver.name},
    )
    return order_repository, service, admin, order, delivery, current_driver


def test_concurrent_status_updates_validate_under_the_transition_lock(
    assigned_delivery, monkeypatch
):
    order_repository, service, admin, order, delivery, _ = assigned_delivery

    lock = TrackingRLock()
    service._transition_lock = lock
    original_get_delivery = service.delivery_repository.get_delivery
    validation_lock_states = []

    def get_delivery(delivery_id):
        validation_lock_states.append(lock.held_by_current_thread)
        return original_get_delivery(delivery_id)

    monkeypatch.setattr(service.delivery_repository, "get_delivery", get_delivery)
    start = Barrier(3)

    def dispatch():
        start.wait()
        try:
            return service.update_status(delivery.id, "out_for_delivery", admin)
        except CheckoutConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [executor.submit(dispatch) for _ in range(2)]
        start.wait()
        results = [result.result(timeout=5) for result in results]

    assert sum(result == "conflict" for result in results) == 1
    assert sum(not isinstance(result, str) for result in results) == 1
    assert validation_lock_states
    assert all(validation_lock_states)
    assert service.delivery_repository.get_delivery(delivery.id)["status"] == (
        "out_for_delivery"
    )
    assert order_repository.get_order(order["id"])["status"] == "out_for_delivery"
    assert service.operation_store.load() == {}


def test_partial_order_write_is_recovered_when_service_restarts(
    assigned_delivery, monkeypatch
):
    order_repository, service, admin, order, delivery, _ = assigned_delivery

    def fail_order_status_write(order_id, status):
        raise DataPersistenceError("Orders.json", "write")

    monkeypatch.setattr(
        order_repository,
        "update_order_status",
        fail_order_status_write,
    )
    with pytest.raises(DataPersistenceError):
        service.update_status(delivery.id, "out_for_delivery", admin)

    assert service.delivery_repository.get_delivery(delivery.id)["status"] == (
        "out_for_delivery"
    )
    assert order_repository.get_order(order["id"])["status"] == "ready"
    assert service.operation_store.load()

    restarted_order_repository = OrderRepository(
        data_dir=order_repository.data_dir
    )
    restarted_service = DeliveryService(
        order_service=OrderService(repository=restarted_order_repository)
    )

    assert restarted_service.delivery_repository.get_delivery(delivery.id)[
        "status"
    ] == "out_for_delivery"
    assert (
        restarted_order_repository.get_order(order["id"])["status"]
        == "out_for_delivery"
    )
    assert restarted_service.operation_store.load() == {}


def test_driver_assignment_cannot_race_with_dispatch(
    assigned_delivery, monkeypatch
):
    order_repository, service, admin, order, delivery, current_driver = (
        assigned_delivery
    )
    replacement_driver = DeliveryDriver(
        id="s02",
        username="replacement-driver",
        name="Replacement Driver",
        email="replacement@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        assigned_restaurants=["r01"],
    )
    monkeypatch.setattr(
        service.user_repository,
        "get_user_data_from_id",
        lambda _: replacement_driver,
    )

    lock = TrackingRLock()
    service._transition_lock = lock
    original_get_delivery = service.delivery_repository.get_delivery
    validation_lock_states = []

    def get_delivery(delivery_id):
        validation_lock_states.append(lock.held_by_current_thread)
        return original_get_delivery(delivery_id)

    monkeypatch.setattr(service.delivery_repository, "get_delivery", get_delivery)
    start = Barrier(3)

    def assign_driver():
        start.wait()
        try:
            return service.assign_driver(delivery.id, replacement_driver.id, admin)
        except CheckoutConflictError:
            return "conflict"

    def dispatch():
        start.wait()
        return service.update_status(delivery.id, "out_for_delivery", admin)

    with ThreadPoolExecutor(max_workers=2) as executor:
        assignment = executor.submit(assign_driver)
        dispatch_result = executor.submit(dispatch)
        start.wait()
        assignment_result = assignment.result(timeout=5)
        dispatch_result = dispatch_result.result(timeout=5)

    assert dispatch_result.status == "out_for_delivery"
    assert validation_lock_states
    assert all(validation_lock_states)

    saved_delivery = service.delivery_repository.get_delivery(delivery.id)
    assert saved_delivery["status"] == "out_for_delivery"
    assert order_repository.get_order(order["id"])["status"] == "out_for_delivery"
    if assignment_result == "conflict":
        assert saved_delivery["assigned_driver"]["user_id"] == current_driver.id
    else:
        assert assignment_result.status == "assigned"
        assert saved_delivery["assigned_driver"]["user_id"] == replacement_driver.id
