"""Order repository."""

from pathlib import Path
from typing import Any, Dict, List, Optional
from app.repositories.generate_id_method import make_id_generator
from app.core.config import get_settings
from app.core.exceptions import OrderNotFoundError
from app.repositories.jsonstore import JsonStore, serialized


class OrderRepository:
    """Reads and writes data/Orders.json."""

    _new_id = staticmethod(make_id_generator("o"))  # o01, o02, ...

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = data_dir or get_settings().data_dir
        self.store = JsonStore(self.data_dir / "Orders.json")
        self.orders: Dict[str, Dict[str, Any]] = self.store.load()

    def get_order(self, order_id: str) -> Dict[str, Any]:
        """Get an order by id."""
        if order_id not in self.orders:
            raise OrderNotFoundError(order_id)
        return self.orders[order_id]

    def list_orders_for_customer(self, customer_id: str) -> List[Dict[str, Any]]:
        """Get all orders for a customer."""
        return [order for order in self.orders.values() if order["customer_id"] == customer_id]

    def list_orders_for_restaurant(self, restaurant_id: str) -> List[Dict[str, Any]]:
        """Get all orders for a restaurant."""
        return [
            order
            for order in self.orders.values()
            if order["restaurant_id"] == restaurant_id
        ]

    def find_checkout_order(self, checkout_id: str) -> Optional[Dict[str, Any]]:
        """Check durable order records for an interrupted checkout."""
        self.orders = self.store.load()
        return next(
            (order for order in self.orders.values() if order.get("_checkout_id") == checkout_id),
            None,
        )

    @serialized
    def create_order(self, order_data: Dict[str, Any]) -> Dict[str, Any]:
        """Save a new order."""
        self.orders = self.store.load()
        order = {**order_data, "id": self._new_id(self.orders.keys())}
        self.store.save({**self.orders, order["id"]: order})
        self.orders[order["id"]] = order
        return order

    @serialized
    def update_order_status(self, order_id: str, status: str) -> Dict[str, Any]:
        """Persist a status change without modifying the order snapshot."""
        self.orders = self.store.load()
        order = self.get_order(order_id)
        updated_order = {**order, "status": status}
        self.store.save({**self.orders, order_id: updated_order})
        self.orders[order_id] = updated_order
        return updated_order

    @serialized
    def update_delivery_address(
        self, order_id: str, delivery_address: str
    ) -> Dict[str, Any]:
        """Persist a delivery address change without modifying other orders."""
        self.orders = self.store.load()
        order = self.get_order(order_id)
        updated_order = {**order, "delivery_address": delivery_address}
        updated_order.setdefault("checkout_delivery_address", order["delivery_address"])
        self.store.save({**self.orders, order_id: updated_order})
        self.orders[order_id] = updated_order
        return updated_order
