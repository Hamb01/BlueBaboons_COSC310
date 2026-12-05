import pytest

from app.api.deps import get_current_user
from app.main import app


def auth_headers(user_repository, user_id):
    token = user_repository.generate_web_token(user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def specialty_client(client):
    app.dependency_overrides.pop(get_current_user, None)
    yield client
    app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize(
    ("role", "role_fields"),
    [
        ("admin", {"managed_restaurants": ["r01"]}),
        ("owner", {"managed_restaurants": [], "owned_restaurants": []}),
        ("developer", {}),
        ("delivery_driver", {"assigned_restaurants": ["r01"]}),
    ],
)
def test_specialty_registration_creates_inactive_account(
    specialty_client, isolated_user_repo, role, role_fields
):
    payload = {
        "role": role,
        "username": f"new_{role}",
        "name": "Pending Account",
        "email": f"{role}@example.com",
        "password": "secure-test-password",
        **role_fields,
    }

    response = specialty_client.post("/users/specialty", json=payload)

    assert response.status_code == 201, response.text
    account = response.json()
    assert account["role"] == role
    assert account["account_is_active"] is False
    stored = isolated_user_repo.get_user_data_from_id(account["id"])
    assert stored.account_is_active is False
    assert specialty_client.post(
        "/auth/login",
        data={"username": payload["username"], "password": payload["password"]},
    ).status_code == 403


def test_owner_can_only_see_and_approve_admins_and_drivers_for_owned_restaurants(
    specialty_client, isolated_user_repo
):
    admin = specialty_client.post(
        "/users/specialty",
        json={
            "role": "admin",
            "username": "r01-admin",
            "name": "Restaurant Admin",
            "email": "r01-admin@example.com",
            "password": "secure-test-password",
            "managed_restaurants": ["r01"],
        },
    ).json()
    other_driver = specialty_client.post(
        "/users/specialty",
        json={
            "role": "delivery_driver",
            "username": "r02-driver",
            "name": "Other Restaurant Driver",
            "email": "r02-driver@example.com",
            "password": "secure-test-password",
            "assigned_restaurants": ["r02"],
        },
    ).json()
    owner_headers = auth_headers(isolated_user_repo, "o01")

    pending = specialty_client.get(
        "/users/pending-approvals", headers=owner_headers
    )
    assert pending.status_code == 200
    assert [account["id"] for account in pending.json()] == [admin["id"]]

    denied = specialty_client.patch(
        f"/users/{other_driver['id']}/activate", headers=owner_headers
    )
    assert denied.status_code == 403
    assert not isolated_user_repo.get_user_data_from_id(
        other_driver["id"]
    ).account_is_active

    approved = specialty_client.patch(
        f"/users/{admin['id']}/activate", headers=owner_headers
    )
    assert approved.status_code == 200
    assert approved.json()["account_is_active"] is True
    assert isolated_user_repo.get_user_data_from_id(admin["id"]).account_is_active


def test_only_developer_can_approve_owner_or_developer_accounts(
    specialty_client, isolated_user_repo
):
    owner = specialty_client.post(
        "/users/specialty",
        json={
            "role": "owner",
            "username": "pending-owner",
            "name": "Pending Owner",
            "email": "pending-owner@example.com",
            "password": "secure-test-password",
            "managed_restaurants": [],
            "owned_restaurants": [],
        },
    ).json()
    developer = specialty_client.post(
        "/users/specialty",
        json={
            "role": "developer",
            "username": "pending-developer",
            "name": "Pending Developer",
            "email": "pending-developer@example.com",
            "password": "secure-test-password",
        },
    ).json()

    owner_denied = specialty_client.patch(
        f"/users/{developer['id']}/activate",
        headers=auth_headers(isolated_user_repo, "o01"),
    )
    assert owner_denied.status_code == 403

    developer_approver = {
        "id": "d99",
        "username": "existing-developer",
        "name": "Existing Developer",
        "email": "developer@example.com",
        "password": "hashed",
        "hash_salt": "salt",
        "account_is_active": True,
    }
    isolated_user_repo.users["d99"] = developer_approver
    isolated_user_repo.store.save(isolated_user_repo.users)
    developer_headers = auth_headers(isolated_user_repo, "d99")

    pending = specialty_client.get(
        "/users/pending-approvals", headers=developer_headers
    )
    assert {account["id"] for account in pending.json()} == {
        owner["id"],
        developer["id"],
    }
    for account in (owner, developer):
        response = specialty_client.patch(
            f"/users/{account['id']}/activate", headers=developer_headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["account_is_active"] is True


def test_customers_cannot_list_or_approve_specialty_accounts(
    specialty_client, isolated_user_repo
):
    customer_headers = auth_headers(isolated_user_repo, "c01")

    assert specialty_client.get(
        "/users/pending-approvals", headers=customer_headers
    ).status_code == 403
    assert specialty_client.patch(
        "/users/o01/activate", headers=customer_headers
    ).status_code == 403
