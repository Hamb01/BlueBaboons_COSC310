"""Reporting service tests."""

import pytest

from app.core.exceptions import UserNotAuthorizedError
from app.repositories.order_repository import OrderRepository
from app.schemas.report_schema import OrderReportsResponse
from app.schemas.user_schema import (
    Customer,
    Developer,
    RestaurantAdmin,
    RestaurantOwner,
)
from app.services.reporting_service import ReportingService


@pytest.fixture
def reporting_service(empty_isolated_data_dir):
    repository = OrderRepository(data_dir=empty_isolated_data_dir)
    return ReportingService(repository), repository


def make_order(
    status="delivered",
    restaurant_id="r01",
    menu_item_id="m01",
    name="Beef Taco",
    quantity=1,
    total=5.0,
):
    return {
        "customer_id": "c01",
        "restaurant_id": restaurant_id,
        "status": status,
        "items": [
            {
                "menu_item_id": menu_item_id,
                "name": name,
                "quantity": quantity,
            }
        ],
        "total": total,
    }


def make_admin():
    return RestaurantAdmin(
        id="a01",
        username="admin",
        name="Admin",
        email="admin@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        managed_restaurants=[],
    )


def test_reports_use_delivered_orders_and_sort_ties_without_writing(
    reporting_service,
):
    service, repository = reporting_service
    for order in (
        make_order(menu_item_id="m02", name="Chicken Taco", quantity=4, total=18.0),
        make_order(menu_item_id="m01", quantity=4, total=20.0),
        make_order(
            restaurant_id="r02", menu_item_id="m01", quantity=4, total=21.0
        ),
        make_order(status="cancelled", quantity=100, total=1000.0),
        make_order(status="preparing", quantity=50, total=500.0),
        make_order(status="ready", quantity=25, total=250.0),
        make_order(status="out_for_delivery", quantity=10, total=100.0),
    ):
        repository.create_order(order)

    legacy_order = make_order(quantity=75, total=750.0)
    legacy_order.pop("status")
    repository.create_order(legacy_order)
    orders_file_before = repository.store.path.read_bytes()

    report = service.get_order_reports(make_admin())

    assert report == OrderReportsResponse(
        revenue_by_restaurant=[
            {"restaurant_id": "r01", "revenue": 38.0},
            {"restaurant_id": "r02", "revenue": 21.0},
        ],
        most_ordered_items=[
            {
                "restaurant_id": "r01",
                "menu_item_id": "m01",
                "name": "Beef Taco",
                "quantity": 4,
            },
            {
                "restaurant_id": "r01",
                "menu_item_id": "m02",
                "name": "Chicken Taco",
                "quantity": 4,
            },
            {
                "restaurant_id": "r02",
                "menu_item_id": "m01",
                "name": "Beef Taco",
                "quantity": 4,
            },
        ],
        order_counts_by_status=[
            {"status": "cancelled", "count": 1},
            {"status": "delivered", "count": 3},
            {"status": "out_for_delivery", "count": 1},
            {"status": "placed", "count": 1},
            {"status": "preparing", "count": 1},
            {"status": "ready", "count": 1},
        ],
    )
    assert repository.store.path.read_bytes() == orders_file_before


def test_empty_order_repository_returns_empty_report_lists(reporting_service):
    service, repository = reporting_service
    orders_file_before = repository.store.path.read_bytes()

    report = service.get_order_reports(make_admin())

    assert report == OrderReportsResponse()
    assert repository.store.path.read_bytes() == orders_file_before


def test_only_restaurant_admins_can_access_reports(reporting_service):
    service, _ = reporting_service
    denied_users = [
        RestaurantOwner(
            id="o01",
            username="owner",
            name="Owner",
            email="owner@example.com",
            password="hashed",
            hash_salt="salt",
            account_is_active=True,
            managed_restaurants=["r01"],
            owned_restaurants=["r01"],
        ),
        Developer(
            id="d01",
            username="developer",
            name="Developer",
            email="developer@example.com",
            password="hashed",
            hash_salt="salt",
            account_is_active=True,
        ),
        Customer(
            id="c01",
            username="customer",
            name="Customer",
            email="customer@example.com",
            password="hashed",
            hash_salt="salt",
            account_is_active=True,
            address="123 Main St",
            city="Lake Country",
            province="BC",
            postal_code="V4V 1A1",
            balance=0,
        ),
    ]

    for user in denied_users:
        with pytest.raises(UserNotAuthorizedError):
            service.get_order_reports(user)
