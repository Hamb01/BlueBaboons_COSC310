"""Order reporting service and API tests."""

import pytest

from app.api.deps import get_current_user, get_order_repository
from app.core.exceptions import UserNotAuthorizedError
from app.main import app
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


@pytest.fixture
def order_repo(isolated_data_dir):
    repository = OrderRepository(data_dir=isolated_data_dir)
    repository.store.save({})
    repository.orders = {}
    return repository


@pytest.fixture
def reporting_api(client, order_repo):
    app.dependency_overrides[get_order_repository] = lambda: order_repo
    app.dependency_overrides.pop(get_current_user, None)
    return client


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


def make_owner():
    return RestaurantOwner(
        id="o01",
        username="owner",
        name="Owner",
        email="owner@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        managed_restaurants=["r01", "r02"],
        owned_restaurants=["r01", "r02"],
    )


def login(user_repo, user_id):
    return {"Authorization": f"Bearer {user_repo.generate_web_token(user_id)}"}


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


def test_restaurant_owner_reports_include_only_restaurants_they_own(
    reporting_service,
):
    service, repository = reporting_service
    service.restaurant_repository.restaurants = {
        "r01": {"id": "r01", "owner_id": "o01"},
        "r02": {"id": "r02", "owner_id": "o02"},
    }
    service.restaurant_repository.save_to_file()
    repository.create_order(make_order(restaurant_id="r01", total=12.0))
    repository.create_order(make_order(restaurant_id="r02", total=30.0))
    repository.create_order(make_order(restaurant_id="r02", status="cancelled"))

    report = service.get_order_reports(make_owner())

    assert report == OrderReportsResponse(
        revenue_by_restaurant=[{"restaurant_id": "r01", "revenue": 12.0}],
        most_ordered_items=[
            {
                "restaurant_id": "r01",
                "menu_item_id": "m01",
                "name": "Beef Taco",
                "quantity": 1,
            }
        ],
        order_counts_by_status=[{"status": "delivered", "count": 1}],
    )


def test_other_roles_cannot_access_reports(reporting_service):
    service, _ = reporting_service
    denied_users = [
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


def test_restaurant_admin_can_get_order_reports(
    reporting_api, order_repo, isolated_user_repo
):
    order_repo.create_order(
        {
            "customer_id": "c01",
            "restaurant_id": "r01",
            "status": "delivered",
            "total": 12.5,
            "items": [
                {
                    "menu_item_id": "m01",
                    "name": "Beef Taco",
                    "quantity": 2,
                }
            ],
        }
    )
    order_repo.create_order(
        {
            "customer_id": "c01",
            "restaurant_id": "r01",
            "status": "cancelled",
            "total": 50.0,
            "items": [
                {
                    "menu_item_id": "m01",
                    "name": "Beef Taco",
                    "quantity": 10,
                }
            ],
        }
    )

    response = reporting_api.get(
        "/reports/orders",
        headers=login(isolated_user_repo, "a01"),
    )

    assert response.status_code == 200
    assert response.json() == {
        "revenue_by_restaurant": [{"restaurant_id": "r01", "revenue": 12.5}],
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


def test_restaurant_owner_api_reports_are_scoped_to_owned_restaurants(
    reporting_api, order_repo, isolated_user_repo
):
    order_repo.create_order(make_order(restaurant_id="r01", total=12.5))
    order_repo.create_order(make_order(restaurant_id="r02", total=30.0))

    owner_response = reporting_api.get(
        "/reports/orders",
        headers=login(isolated_user_repo, "o01"),
    )

    assert owner_response.status_code == 200
    assert owner_response.json() == {
        "revenue_by_restaurant": [{"restaurant_id": "r01", "revenue": 12.5}],
        "most_ordered_items": [
            {
                "restaurant_id": "r01",
                "menu_item_id": "m01",
                "name": "Beef Taco",
                "quantity": 1,
            }
        ],
        "order_counts_by_status": [{"status": "delivered", "count": 1}],
    }

    admin_response = reporting_api.get(
        "/reports/orders",
        headers=login(isolated_user_repo, "a01"),
    )
    assert admin_response.status_code == 200
    assert admin_response.json()["revenue_by_restaurant"] == [
        {"restaurant_id": "r01", "revenue": 12.5},
        {"restaurant_id": "r02", "revenue": 30.0},
    ]


def test_order_reports_require_authentication_and_authorized_role(
    reporting_api, isolated_user_repo
):
    developer = Developer(
        id="d01",
        username="developer",
        name="Developer",
        email="developer@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
    )
    isolated_user_repo.users[developer.id] = developer.model_dump()
    isolated_user_repo.store.save(isolated_user_repo.users)

    assert reporting_api.get("/reports/orders").status_code == 401
    for user_id in ("c01", "d01"):
        response = reporting_api.get(
            "/reports/orders",
            headers=login(isolated_user_repo, user_id),
        )
        assert response.status_code == 403
