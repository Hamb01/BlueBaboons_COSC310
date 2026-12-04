"""Repository for delivery records persisted in Deliveries.json."""

from pathlib import Path
from threading import RLock
from typing import Any, Dict, Optional

from app.core.config import get_settings
from app.core.exceptions import CheckoutConflictError
from app.repositories.generate_id_method import make_id_generator
from app.repositories.jsonstore import JsonStore
from app.schemas.delivery_schema import Delivery, DeliveryDriver

ACTIVE_DELIVERY_STATUSES = {
    "pending",
    "assigned",
    "out_for_delivery",
}


class DeliveryRepository:
    """Reads and writes delivery records using atomic JSON replacement."""

    _new_id = staticmethod(make_id_generator("d"))
    _write_lock = RLock()

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = data_dir or get_settings().data_dir
        self.store = JsonStore(self.data_dir / "Deliveries.json")
        self.deliveries: Dict[str, Dict[str, Any]] = self.store.load()

    def get_delivery(self, delivery_id: str) -> Optional[Dict[str, Any]]:
        """Return a delivery by ID, or None when no such delivery exists."""
        self.deliveries = self.store.load()
        return self.deliveries.get(delivery_id)

    def get_delivery_for_order(self, order_id: str) -> Optional[Dict[str, Any]]:
        """Return the most recently stored delivery linked to an order."""
        self.deliveries = self.store.load()
        matches = [
            delivery
            for delivery in self.deliveries.values()
            if delivery.get("order_id") == order_id
        ]
        return matches[-1] if matches else None

    def list_deliveries_for_orders(
        self, order_ids: set[str]
    ) -> list[Dict[str, Any]]:
        """Return persisted deliveries linked to the requested orders."""
        self.deliveries = self.store.load()
        return [
            delivery
            for delivery in self.deliveries.values()
            if delivery.get("order_id") in order_ids
        ]

    def get_active_delivery_for_order(
        self, order_id: str
    ) -> Optional[Dict[str, Any]]:
        """Return the active delivery for an order, if one exists."""
        self.deliveries = self.store.load()
        for delivery in reversed(list(self.deliveries.values())):
            if (
                delivery.get("order_id") == order_id
                and delivery.get("status") in ACTIVE_DELIVERY_STATUSES
            ):
                return delivery
        return None

    def create_delivery(self, delivery_data: Dict[str, Any]) -> Dict[str, Any]:
        """Persist a delivery with a stable ID, rejecting duplicate active records."""
        with self._write_lock:
            current_deliveries = self.store.load()
            order_id = delivery_data["order_id"]
            if any(
                delivery.get("order_id") == order_id
                and delivery.get("status") in ACTIVE_DELIVERY_STATUSES
                for delivery in current_deliveries.values()
            ):
                raise CheckoutConflictError(
                    "An active delivery already exists for this order."
                )

            delivery_id = self._new_id(current_deliveries.keys())
            delivery = Delivery.model_validate(
                {**delivery_data, "id": delivery_id}
            ).model_dump()
            updated_deliveries = {**current_deliveries, delivery_id: delivery}
            self.store.save(updated_deliveries)
            self.deliveries = updated_deliveries
            return delivery

    def assign_driver(
        self, delivery_id: str, driver_data: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Persist an assigned-driver snapshot and mark the delivery assigned."""
        driver = DeliveryDriver.model_validate(driver_data)
        return self._update_delivery(
            delivery_id,
            {
                "assigned_driver": driver.model_dump(),
                "status": "assigned",
            },
        )

    def update_delivery_status(
        self, delivery_id: str, status: str
    ) -> Optional[Dict[str, Any]]:
        """Persist a delivery status without changing its order or driver snapshot."""
        return self._update_delivery(delivery_id, {"status": status})

    def _update_delivery(
        self, delivery_id: str, changes: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        with self._write_lock:
            current_deliveries = self.store.load()
            delivery = current_deliveries.get(delivery_id)
            if delivery is None:
                self.deliveries = current_deliveries
                return None

            updated_delivery = {**delivery, **changes}
            updated_deliveries = {
                **current_deliveries,
                delivery_id: updated_delivery,
            }
            self.store.save(updated_deliveries)
            self.deliveries = updated_deliveries
            return updated_delivery
