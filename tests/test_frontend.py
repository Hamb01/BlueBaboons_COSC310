from fastapi.testclient import TestClient
from app.api.deps import get_cart_repository
from app.main import app
from app.repositories.cart_repository import CartRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.api.deps import get_current_user

def test_frontend_and_assets_are_served(client: TestClient):
    """The frontend loads alongside the API without a separate build server."""
    response = client.get('/ui/')
    assert response.status_code == 200
    assert 'text/html' in response.headers['content-type']
    assert '<form id="filters"' in response.text
    assert '<form id="restaurant-form"' in response.text
    assert client.get('/ui/app.js').status_code == 200
    assert client.get('/ui/styles.css').status_code == 200
    assert client.get('/health').status_code == 200


def test_frontend_management_api_flow(client: TestClient, isolated_data_dir):
    """The form's create/edit payloads persist and remain discoverable."""
    payload = {
        'name': 'Campus Cafe', 'cuisine': 'Cafe', 'location': 'Kelowna',
        'opening_hours': '08:00-17:00', 'isOpen': True, 'owner_id': 'u99',
        'address': '123 Main Street', 'postal_code': 'v1y 2b3',
    }
    response = client.post('/restaurants', json=payload)
    assert response.status_code == 201
    assert response.json()['postal_code'] == 'V1Y 2B3'
    restaurant_id = response.json()['id']
    payload['name'] = 'Updated Campus Cafe'
    payload['isOpen'] = False
    response = client.put(f'/restaurants/{restaurant_id}', json=payload)
    assert response.status_code == 200
    assert response.json()['isOpen'] is False
    response = client.get('/restaurants', params={'search': 'Updated Campus', 'is_open': 'false'})
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]['id'] == restaurant_id
    assert client.get(f'/restaurants/{restaurant_id}').json()['name'] == payload['name']
    empty_menu_response = client.get(f'/restaurants/{restaurant_id}/menu')
    assert empty_menu_response.status_code == 404
    error = empty_menu_response.json()
    assert error['status_code'] == empty_menu_response.status_code
    assert error['message'] == f"Restaurant with id {restaurant_id} has no menu"
    assert error['details'] == 'Menu is empty'
    reloaded = RestaurantRepository(isolated_data_dir)
    assert reloaded.get_restaurant_data(restaurant_id)['name'] == payload['name']


def test_frontend_has_sign_in_and_cart(client: TestClient):
    page = client.get('/ui/').text
    assert '<form id="login-form"' in page
    assert 'id="sign-up"' in page
    assert 'id="open-profile"' in page
    assert '<form id="customer-form"' in page
    assert '<dialog id="cart-dialog"' in page
    assert 'id="open-cart"' in page
    assert 'id="menu-item-form"' in page
    assert 'id="customer-deactivation-form"' in page


def test_frontend_exposes_reports_to_admins_and_restaurant_owners(client: TestClient):
    page = client.get('/ui/').text
    script = client.get('/ui/app.js').text
    assert 'id="open-reports"' in page
    assert '<dialog id="reports-dialog"' in page
    assert "['owner', 'admin'].includes(session()?.role)" in script
    assert "authRequest('/reports/orders')" in script
    assert 'Revenue by restaurant' in script
    assert 'Orders by status' in script


def test_frontend_demo_accounts_include_developer_and_delivery_driver(client: TestClient):
    page = client.get('/ui/').text
    assert 'data-username="Hamb01" data-password="password">Developer</button>' in page
    assert (
        'data-username="mr_driver_guy518" data-password="I_Love_Trucks">'
        'Delivery driver</button>'
    ) in page


def test_frontend_exposes_specialty_registration_and_approvals(client: TestClient):
    page = client.get('/ui/').text
    script = client.get('/ui/app.js').text
    for role in ('admin', 'owner', 'developer', 'delivery_driver'):
        assert f'<option value="{role}">' in page
    assert 'id="open-specialty-registration"' in page
    assert 'id="specialty-form"' in page
    assert 'id="open-approvals"' in page
    assert '/users/specialty' in script
    assert '/users/pending-approvals' in script
    assert '/activate' in script


def test_frontend_delivery_controls_call_delivery_endpoints(client: TestClient):
    page = client.get('/ui/').text
    script = client.get('/ui/app.js').text
    assert '<option value="delivery">Delivery</option>' in page
    assert '<option value="pickup">Pickup</option>' in page
    assert '/delivery-drivers' in script
    assert 'Schedule delivery' in script
    assert 'Start preparing' in script
    assert 'Mark ready' in script
    assert "jsonBody('PATCH', {status: nextStatus})" in script
    assert '/driver`' in script
    assert '/status`' in script
    assert 'Orders & deliveries' in script


def test_frontend_admin_controls_call_management_endpoints(client: TestClient):
    script = client.get('/ui/app.js').text
    assert '/menu`' in script
    assert "method: 'DELETE'" in script
    assert '/deactivate?' in script


def test_frontend_orders_show_and_update_delivery_address(client: TestClient):
    page = client.get('/ui/app.js').text
    assert 'Delivery address:' in page
    assert 'Change address' in page
    assert '/delivery-address' in page
    assert "order.status === 'placed'" in page


def test_frontend_sign_in_and_cart_flow(client: TestClient, isolated_data_dir):
    """The same calls the page makes: log in, who am I, add to cart, open the cart."""
    app.dependency_overrides[get_cart_repository] = lambda: CartRepository(data_dir=isolated_data_dir)
    app.dependency_overrides.pop(get_current_user, None)

    token = client.post(
        '/auth/login',
        data={'username': 'UserName1', 'password': 'HardPassword1234'},
    ).json()['access_token']
    headers = {'Authorization': f'Bearer {token}'}

    identity = client.get('/auth/me', headers=headers)
    assert identity.status_code == 200
    assert identity.json()['role'] == 'customer'

    me = client.get('/customers/me', headers=headers)
    assert me.status_code == 200
    assert me.json()['username'] == 'UserName1'

    added = client.post('/cart/items', headers=headers, json={'restaurant_id': 'r01', 'menu_item_id': 'm01', 'quantity': 1})
    assert added.status_code == 200

    cart = client.get('/cart', headers=headers).json()
    assert [(line['name'], line['quantity']) for line in cart['items']] == [('Beef Taco', 1)]
    assert cart['total'] == 7.99