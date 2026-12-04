from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, RLock, local

from app.core.exceptions import CheckoutConflictError
from app.repositories.order_repository import OrderRepository
from app.schemas.user_schema import RestaurantAdmin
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


def test_concurrent_status_updates_validate_under_the_transition_lock(
    empty_isolated_data_dir, monkeypatch
):
    order_repository = OrderRepository(data_dir=empty_isolated_data_dir)
    order_service = OrderService(repository=order_repository)
    service = DeliveryService(order_service=order_service)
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
    service.delivery_repository.assign_driver(
        delivery.id, {"user_id": "s01", "name": "Test Driver"}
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
