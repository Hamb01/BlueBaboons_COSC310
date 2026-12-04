import json
from pathlib import Path
from typing import Generator
import pytest
from fastapi.testclient import TestClient
from shutil import copytree

from app.main import app
from app.api.deps import get_health_repository, get_health_service
from app.repositories.health_repository import HealthRepository
from app.services.health_service import HealthService

from app.api.deps import get_restaurant_repository, get_restaurant_service, get_user_repository, get_user_service
from app.repositories.restaurant_repository import RestaurantRepository
from app.services.restaurant_service import RestaurantService

from app.repositories.menu_repository import MenuRepository
from app.services.menu_service import MenuService

from app.repositories.user_repository import UserRepository
from app.services.user_service import UserService

from app.repositories.cart_repository import CartRepository
from app.api.deps import get_cart_repository

from app.api.deps import get_current_user
from app.schemas.user_schema import RestaurantAdmin
# this document contains pytest fixtures,
# fixtures are functions that can be injected into other tests 
# they are just setup code so we don't need to redefine this stuff for every indivdual test

############################################################################################
### General Config for all tests
###
### These make sure that all our tests get to use versions of the actual data and methods
### that make up our app without actually interfering with our saved date 
############################################################################################

@pytest.fixture
def isolated_data_dir(empty_isolated_data_dir: Path) -> Path:
    """Provides an isolated directory representing the persistence layer."""

    return populate_test_data(empty_isolated_data_dir)

@pytest.fixture
def empty_isolated_data_dir(tmp_path: Path) -> Path:
    """Provides an isolated directory representing the persistance layer for functions that do not need to read the existing files"""

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    
    carts_file = data_dir / "Carts.json"
    orders_file = data_dir / "Orders.json"
    restaurants_file = data_dir / "Restaurants.json"
    users_file = data_dir / "Users.json"

    for file in [carts_file, orders_file, restaurants_file, users_file]:
        with file.open("w", encoding="utf-8") as f:
            json.dump({}, f)
    
    return data_dir

@pytest.fixture
def client(
    isolated_health_service: HealthService,
    isolated_health_repo: HealthRepository,
    isolated_restaurant_service: RestaurantService,
    isolated_restaurant_repo: RestaurantRepository,
    isolated_user_service: UserService,
    isolated_user_repo: UserRepository,
    isolated_cart_repo: CartRepository,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient fixture with dependency overrides for isolated testing."""

    app.dependency_overrides[get_health_repository] = lambda: isolated_health_repo
    app.dependency_overrides[get_health_service]    = lambda: isolated_health_service
    app.dependency_overrides[get_restaurant_repository] = lambda: isolated_restaurant_repo
    app.dependency_overrides[get_restaurant_service]    = lambda: isolated_restaurant_service
    app.dependency_overrides[get_user_repository] = lambda: isolated_user_repo
    app.dependency_overrides[get_user_service] = lambda: isolated_user_service
    app.dependency_overrides[get_cart_repository] = lambda: isolated_cart_repo
    app.dependency_overrides[get_current_user] = lambda: RestaurantAdmin(
        id="a01",
        username="admin",
        name="Test Admin",
        email="admin@example.com",
        password="hashed",
        hash_salt="salt",
        account_is_active=True,
        managed_restaurants=["r01", "r02"],
    )
    
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()

def populate_test_data(temp_data_dir: Path):
    """Copy Restaurant Data into Isolated Testing Directory"""

    seed_data_dir = Path(__file__).resolve().parents[1] / "tests" / "test_data"
    copytree(seed_data_dir, temp_data_dir, dirs_exist_ok=True)
    return temp_data_dir


############################################################################################
### Config for test_health.py
############################################################################################

@pytest.fixture
def isolated_health_repo(isolated_data_dir: Path) -> HealthRepository:
    return HealthRepository(data_dir = isolated_data_dir)


@pytest.fixture
def isolated_health_service(isolated_health_repo: HealthRepository) -> HealthService:
    return HealthService(repository = isolated_health_repo)


############################################################################################
### Config for restaurants.py
############################################################################################

@pytest.fixture
def isolated_restaurant_repo(isolated_data_dir: Path) -> RestaurantRepository:
    return RestaurantRepository(data_dir = isolated_data_dir)

@pytest.fixture
def isolated_restaurant_service(isolated_restaurant_repo: RestaurantRepository) -> RestaurantService:
    return RestaurantService(repository = isolated_restaurant_repo)


############################################################################################
### Config for test_menu.py
############################################################################################

@pytest.fixture
def isolated_menu_repo(isolated_restaurant_repo: RestaurantRepository) -> MenuRepository:
    return MenuRepository(restaurant_repository = isolated_restaurant_repo)

@pytest.fixture
def isolated_menu_service(isolated_menu_repo: MenuRepository) -> MenuService:
    return MenuService(repository = isolated_menu_repo)

############################################################################################
### Config for test_user_login_and_verification.py
############################################################################################

@pytest.fixture
def isolated_user_repo(isolated_data_dir: Path) -> UserRepository:
    return UserRepository(data_dir = isolated_data_dir)

@pytest.fixture
def isolated_user_service(isolated_user_repo: UserRepository) -> UserService:
    return UserService(repository = isolated_user_repo)

############################################################################################
### Config for cart repository
############################################################################################

@pytest.fixture
def isolated_cart_repo(isolated_data_dir: Path) -> CartRepository:
    return CartRepository(data_dir = isolated_data_dir)