"""Read-only reporting over persisted order snapshots."""

from collections import Counter, defaultdict
from decimal import Decimal

from app.core.exceptions import UserNotAuthorizedError
from app.repositories.order_repository import OrderRepository
from app.schemas.report_schema import (
    MostOrderedItemReport,
    OrderReportsResponse,
    OrderStatusCountReport,
    RestaurantRevenueReport,
)
from app.schemas.user_schema import RestaurantAdmin, User


class ReportingService:
    """Calculates platform order reports for restaurant administrators."""

    def __init__(self, order_repository: OrderRepository):
        self.order_repository = order_repository

    def get_order_reports(self, current_user: User) -> OrderReportsResponse:
        """Return reports from persisted order snapshots without modifying them."""
        if type(current_user) is not RestaurantAdmin:
            raise UserNotAuthorizedError(forbidden_action="view platform reports")

        orders = list(self.order_repository.orders.values())
        status_counts = Counter(order.get("status", "placed") for order in orders)
        revenue_by_restaurant: defaultdict[str, Decimal] = defaultdict(Decimal)
        item_quantities: defaultdict[tuple[str, str], int] = defaultdict(int)
        item_name_quantities: defaultdict[tuple[str, str], Counter[str]] = defaultdict(
            Counter
        )

        for order in orders:
            if order.get("status", "placed") != "delivered":
                continue

            restaurant_id = order["restaurant_id"]
            revenue_by_restaurant[restaurant_id] += Decimal(str(order["total"]))
            for item in order["items"]:
                item_key = (restaurant_id, item["menu_item_id"])
                item_quantities[item_key] += item["quantity"]
                item_name_quantities[item_key][item["name"]] += item["quantity"]

        revenue_report = [
            RestaurantRevenueReport(
                restaurant_id=restaurant_id,
                revenue=float(revenue),
            )
            for restaurant_id, revenue in sorted(revenue_by_restaurant.items())
        ]
        most_ordered_items = [
            MostOrderedItemReport(
                restaurant_id=restaurant_id,
                menu_item_id=menu_item_id,
                name=min(
                    item_name_quantities[(restaurant_id, menu_item_id)].items(),
                    key=lambda entry: (-entry[1], entry[0]),
                )[0],
                quantity=quantity,
            )
            for (restaurant_id, menu_item_id), quantity in sorted(
                item_quantities.items(),
                key=lambda entry: (-entry[1], entry[0][0], entry[0][1]),
            )
        ]
        order_status_report = [
            OrderStatusCountReport(status=status, count=count)
            for status, count in sorted(status_counts.items())
        ]

        return OrderReportsResponse(
            revenue_by_restaurant=revenue_report,
            most_ordered_items=most_ordered_items,
            order_counts_by_status=order_status_report,
        )
