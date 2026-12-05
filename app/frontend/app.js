const $ = selector => document.querySelector(selector);
const filters = $('#filters');
const restaurantList = $('#restaurants');
const details = $('#details');
const notice = $('#notice');
const editor = $('#editor');
const restaurantForm = $('#restaurant-form');
const menuItemEditor = $('#menu-item-editor');
const menuItemForm = $('#menu-item-form');
const customerDeactivationDialog = $('#customer-deactivation-dialog');
const customerDeactivationForm = $('#customer-deactivation-form');
const loginDialog = $('#login-dialog');
const loginForm = $('#login-form');
const customerDialog = $('#customer-dialog');
const customerForm = $('#customer-form');
const specialtyDialog = $('#specialty-dialog');
const specialtyForm = $('#specialty-form');
const approvalsDialog = $('#approvals-dialog');
const profileFields = ['name', 'email', 'address', 'city', 'province', 'postal_code'];
let editingProfile = false;
const cartDialog = $('#cart-dialog');
const ordersDialog = $('#orders-dialog');
const reportsDialog = $('#reports-dialog');
const restaurantsById = new Map();
let editingId = null;
let listRequest = 0;
let detailRequest = 0;
let noticeTimer = null;
let authenticatedUser = null;
let menuRestaurantId = null;

// Use textContent for API data so names are always displayed as text.
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function icon(name) {
  const node = element('i', undefined, `ph ph-${name}`);
  node.setAttribute('aria-hidden', 'true');
  return node;
}

function button(label, className, iconName) {
  const node = element('button', undefined, className);
  node.type = 'button';
  if (iconName) node.append(icon(iconName));
  if (label) node.append(document.createTextNode(label));
  return node;
}

const money = value => `$${Number(value).toFixed(2)}`;

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Cannot reach the server. Check your connection and try again.');
  }
  if (!response.ok) {
    let message = `Request failed (${response.status}). Please try again.`;
    try {
      const error = await response.json();
      if (typeof error.message === 'string') {
        message = error.message;
        if (typeof error.details === 'string' && error.details) message += ` ${error.details}`;
      } else if (typeof error.detail === 'string') {
        message = error.detail;
      } else if (Array.isArray(error.detail)) {
        message = error.detail.map(item => `${item.loc.slice(1).join('.')}: ${item.msg}`).join('; ');
      }
    } catch { /* Keep the default message for a non-JSON response. */ }
    const failure = new Error(message);
    failure.status = response.status;
    throw failure;
  }
  return response.status === 204 ? null : response.json();
}

function showMessage(text, isError = false) {
  clearTimeout(noticeTimer);
  notice.textContent = text;
  notice.className = `show${isError ? ' error' : ''}`;
  noticeTimer = setTimeout(() => { notice.className = isError ? 'error' : ''; }, isError ? 6000 : 3200);
}

// ---------------------------------------------------------------- session
// The token is kept in localStorage so a refresh keeps you signed in.
function getToken() {
  try { return localStorage.getItem('bb_token'); } catch { return null; }
}

function setToken(token) {
  try {
    if (token) localStorage.setItem('bb_token', token);
    else localStorage.removeItem('bb_token');
  } catch { /* Private browsing: stay signed in until the page closes. */ }
}

function session() {
  return authenticatedUser;
}

const isCustomer = () => session()?.role === 'customer';
const isStaff = () => ['owner', 'admin', 'developer'].includes(session()?.role);
const isAdmin = () => ['admin', 'developer'].includes(session()?.role);
const canViewReports = () => ['owner', 'admin'].includes(session()?.role);

function canManageDeliveries(restaurant) {
  const user = session();
  return user?.role === 'admin'
    || (user?.role === 'owner' && restaurant.owner_id === user.id);
}

function canManage(restaurant) {
  const user = session();
  if (!user) return false;
  if (user.role === 'admin' || user.role === 'developer') return true;
  return user.role === 'owner' && restaurant.owner_id === user.id;
}

function authRequest(path, options = {}) {
  const headers = {...(options.headers || {}), Authorization: `Bearer ${getToken()}`};
  return request(path, {...options, headers}).catch(error => {
    if (error.status === 401) {
      setToken(null);
      showSignedOut();
    }
    throw error;
  });
}

const jsonBody = (method, body) => ({method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});

function setAccountLabel(name, role) {
  const chip = $('#account');
  chip.replaceChildren(document.createTextNode('Hi, '), element('strong', name));
  if (role !== 'customer') chip.append(document.createTextNode(` (${role})`));
  chip.hidden = false;
}

function showSignedOut() {
  authenticatedUser = null;
  $('#account').hidden = true;
  $('#sign-in').hidden = false;
  $('#sign-up').hidden = false;
  $('#open-profile').hidden = true;
  $('#sign-out').hidden = true;
  $('#open-orders').hidden = true;
  $('#open-reports').hidden = true;
  $('#open-customer-management').hidden = true;
  $('#open-approvals').hidden = true;
  $('#open-cart').hidden = false;
  $('#create-restaurant').hidden = true;
  setCartCount(0);
}

async function refreshAccount() {
  if (!getToken()) {
    return showSignedOut();
  }
  try {
    authenticatedUser = await authRequest('/auth/me');
  } catch (error) {
    authenticatedUser = null;
    showSignedOut();
    showMessage(error.message, true);
    return;
  }
  const user = session();
  $('#sign-in').hidden = true;
  $('#sign-up').hidden = true;
  $('#open-profile').hidden = user.role !== 'customer';
  $('#open-reports').hidden = !canViewReports();
  $('#sign-out').hidden = false;
  $('#open-approvals').hidden = !['owner', 'developer'].includes(user.role);
  if (user.role === 'customer') {
    $('#open-customer-management').hidden = true;
    $('#open-orders').hidden = false;
    $('#open-cart').hidden = false;
    $('#create-restaurant').hidden = true;
    setAccountLabel(user.name.split(' ')[0], user.role);
    try {
      await refreshCart();
    } catch (error) {
      showMessage(error.message, true);
    }
  } else {
    $('#open-customer-management').hidden = !isAdmin();
    setAccountLabel(user.name.split(' ')[0], user.role);
    $('#open-orders').hidden = true;
    $('#open-cart').hidden = true;
    $('#create-restaurant').hidden = !isStaff();
  }
}

loginForm.addEventListener('submit', async event => {
  event.preventDefault();
  const submit = $('#submit-login');
  submit.disabled = true;
  $('#login-error').textContent = '';
  $('#login-status').textContent = '';
  try {
    const tokenResponse = await request('/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: new URLSearchParams({
        username: loginForm.elements.username.value.trim(),
        password: loginForm.elements.password.value,
      }),
    });
    const token = tokenResponse.access_token;
    setToken(token);
    loginDialog.close();
    loginForm.reset();
    await refreshAccount();
    showMessage('Signed in.');
    const selected = restaurantList.querySelector('[aria-pressed="true"]');
    if (selected) showRestaurant(selected.dataset.id);
  } catch (error) {
    $('#login-error').textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});

for (const chip of document.querySelectorAll('.demo-accounts .chip')) {
  chip.addEventListener('click', () => {
    loginForm.elements.username.value = chip.dataset.username;
    loginForm.elements.password.value = chip.dataset.password;
    $('#submit-login').focus();
  });
}

$('#sign-in').addEventListener('click', () => askToSignIn());
$('#close-login').addEventListener('click', () => loginDialog.close());
$('#sign-out').addEventListener('click', () => {
  setToken(null);
  showSignedOut();
  showMessage('Signed out.');
  const selected = restaurantList.querySelector('[aria-pressed="true"]');
  if (selected) showRestaurant(selected.dataset.id);
});

function askToSignIn(message) {
  $('#login-status').textContent = '';
  $('#login-error').textContent = '';
  if (message) showMessage(message);
  loginDialog.showModal();
}

// ---------------------------------------------------------------- customer account
const customerInputs = customerForm.elements;
const customerError = $('#customer-error');

function setCustomerFormBusy(busy) {
  $('#customer-fields').disabled = busy;
  $('#save-customer').disabled = busy;
  $('#deactivate-customer').disabled = busy;
  $('#close-customer').disabled = busy;
}

async function openCustomerForm(profile) {
  editingProfile = profile;
  customerForm.reset();
  customerError.textContent = '';
  const title = profile ? 'My profile' : 'Create account';
  $('#customer-title').textContent = title;
  $('#save-customer').textContent = profile ? 'Save changes' : title;
  $('#customer-password').hidden = profile;
  $('#open-specialty-registration').hidden = profile;
  customerInputs.password.disabled = profile;
  customerInputs.username.readOnly = profile;
  $('#deactivate-customer').hidden = true;
  setCustomerFormBusy(profile);
  customerDialog.showModal();

  if (!profile) return;
  try {
    const me = await authRequest('/customers/me');
    for (const name of ['username', ...profileFields]) customerInputs[name].value = me[name];
    setCustomerFormBusy(false);
    $('#deactivate-customer').hidden = false;
  } catch (error) {
    customerError.textContent = error.message;
    $('#close-customer').disabled = false;
  }
}

$('#sign-up').addEventListener('click', () => openCustomerForm(false));
$('#open-profile').addEventListener('click', () => openCustomerForm(true));
$('#close-customer').addEventListener('click', () => customerDialog.close());
customerDialog.addEventListener('cancel', event => {
  if ($('#close-customer').disabled) event.preventDefault();
});

customerForm.addEventListener('submit', async event => {
  event.preventDefault();
  const payload = Object.fromEntries(profileFields.map(name => [name, customerInputs[name].value.trim()]));
  if (!editingProfile) {
    payload.username = customerInputs.username.value.trim();
    payload.password = customerInputs.password.value;
  }
  setCustomerFormBusy(true);
  customerError.textContent = '';
  try {
    if (editingProfile) {
      const me = await authRequest('/customers/me', jsonBody('PATCH', payload));
      setAccountLabel(me.name.split(' ')[0], 'customer');
      customerDialog.close();
      showMessage('Profile saved.');
    } else {
      await request('/customers', jsonBody('POST', payload));
      customerDialog.close();
      loginForm.reset();
      loginForm.elements.username.value = payload.username;
      $('#login-error').textContent = '';
      $('#login-status').textContent = 'Account created. Sign in with your new password.';
      loginDialog.showModal();
      loginForm.elements.password.focus();
    }
    customerForm.reset();
  } catch (error) {
    customerError.textContent = error.message;
  } finally {
    setCustomerFormBusy(false);
  }
});

let specialtyRestaurantsPromise = null;

async function updateSpecialtyFields() {
  const role = specialtyForm.elements.role.value;
  const managedSection = $('#specialty-managed-restaurants');
  const assignedSection = $('#specialty-assigned-restaurants');
  const managedSelect = specialtyForm.elements.managed_restaurants;
  const assignedSelect = specialtyForm.elements.assigned_restaurants;
  const needsManaged = role === 'admin';
  const needsAssigned = role === 'delivery_driver';

  managedSection.hidden = !needsManaged;
  managedSelect.disabled = !needsManaged;
  managedSelect.required = needsManaged;
  assignedSection.hidden = !needsAssigned;
  assignedSelect.disabled = !needsAssigned;
  assignedSelect.required = needsAssigned;
  $('#specialty-error').textContent = '';
  if (!needsManaged && !needsAssigned) return;

  managedSelect.disabled = true;
  assignedSelect.disabled = true;
  try {
    if (!specialtyRestaurantsPromise) {
      specialtyRestaurantsPromise = request('/restaurants').catch(error => {
        specialtyRestaurantsPromise = null;
        throw error;
      });
    }
    const restaurants = await specialtyRestaurantsPromise;
    if (specialtyForm.elements.role.value !== role) return;
    for (const select of [managedSelect, assignedSelect]) {
      const selectedValues = new Set(
        Array.from(select.selectedOptions, option => option.value),
      );
      select.replaceChildren(...restaurants.map(restaurant => {
        const option = element('option', restaurant.name);
        option.value = restaurant.id;
        option.selected = selectedValues.has(restaurant.id);
        return option;
      }));
    }
    managedSelect.disabled = !needsManaged;
    assignedSelect.disabled = !needsAssigned;
  } catch (error) {
    $('#specialty-error').textContent = error.message;
  }
}

function openSpecialtyForm() {
  customerDialog.close();
  specialtyForm.reset();
  $('#specialty-error').textContent = '';
  updateSpecialtyFields();
  specialtyDialog.showModal();
}

$('#open-specialty-registration').addEventListener('click', openSpecialtyForm);
$('#close-specialty').addEventListener('click', () => specialtyDialog.close());
specialtyForm.elements.role.addEventListener('change', updateSpecialtyFields);

specialtyForm.addEventListener('submit', async event => {
  event.preventDefault();
  const role = specialtyForm.elements.role.value;
  const payload = {
    role,
    username: specialtyForm.elements.username.value.trim(),
    name: specialtyForm.elements.name.value.trim(),
    email: specialtyForm.elements.email.value.trim(),
    password: specialtyForm.elements.password.value,
  };
  if (role === 'admin') {
    payload.managed_restaurants = Array.from(
      specialtyForm.elements.managed_restaurants.selectedOptions,
      option => option.value,
    );
  } else if (role === 'owner') {
    payload.managed_restaurants = [];
    payload.owned_restaurants = [];
  } else if (role === 'delivery_driver') {
    payload.assigned_restaurants = Array.from(
      specialtyForm.elements.assigned_restaurants.selectedOptions,
      option => option.value,
    );
  }

  const submit = $('#submit-specialty');
  submit.disabled = true;
  $('#close-specialty').disabled = true;
  $('#specialty-error').textContent = '';
  try {
    await request('/users/specialty', jsonBody('POST', payload));
    specialtyDialog.close();
    specialtyForm.reset();
    loginForm.reset();
    loginForm.elements.username.value = payload.username;
    $('#login-error').textContent = '';
    $('#login-status').textContent =
      'Account request submitted. It remains inactive until approved.';
    loginDialog.showModal();
    loginForm.elements.password.focus();
  } catch (error) {
    $('#specialty-error').textContent = error.message;
  } finally {
    submit.disabled = false;
    $('#close-specialty').disabled = false;
  }
});

const approvalsList = $('#approvals-list');
const approvalsFeedback = $('#approvals-feedback');
let approvalsRequest = 0;

const specialtyRoleLabels = {
  admin: 'Restaurant admin',
  owner: 'Restaurant owner',
  developer: 'Developer',
  delivery_driver: 'Delivery driver',
};

function setApprovalsFeedback(message, isError = false) {
  approvalsFeedback.textContent = message;
  approvalsFeedback.classList.toggle('error', isError);
}

async function refreshPendingApprovals() {
  const requestId = ++approvalsRequest;
  const refresh = $('#refresh-approvals');
  refresh.disabled = true;
  approvalsList.setAttribute('aria-busy', 'true');
  setApprovalsFeedback('');
  try {
    const accounts = await authRequest('/users/pending-approvals');
    if (requestId !== approvalsRequest || !approvalsDialog.open) return;
    if (accounts.length === 0) {
      approvalsList.replaceChildren(
        element('p', 'No accounts are waiting for your approval.', 'empty-state'),
      );
      return;
    }

    approvalsList.replaceChildren(...accounts.map(account => {
      const card = element('article', undefined, 'order-card');
      const header = element('header');
      header.append(
        element('strong', account.name),
        element('span', specialtyRoleLabels[account.role] || account.role),
      );
      card.append(
        header,
        element('p', `${account.username} · ${account.email}`, 'order-meta'),
      );
      if (account.restaurant_ids.length) {
        card.append(element(
          'p',
          `Restaurants: ${account.restaurant_ids.join(', ')}`,
          'order-meta',
        ));
      }
      const approve = button('Approve account', 'primary small', 'user-check');
      approve.addEventListener('click', async () => {
        approve.disabled = true;
        try {
          await authRequest(
            `/users/${encodeURIComponent(account.id)}/activate`,
            {method: 'PATCH'},
          );
          showMessage(`${account.name}'s account is now active.`);
          await refreshPendingApprovals();
        } catch (error) {
          setApprovalsFeedback(error.message, true);
          approve.disabled = false;
        }
      });
      card.append(approve);
      return card;
    }));
  } catch (error) {
    if (requestId === approvalsRequest) {
      approvalsList.replaceChildren();
      setApprovalsFeedback(error.message, true);
    }
  } finally {
    if (requestId === approvalsRequest) {
      approvalsList.removeAttribute('aria-busy');
      refresh.disabled = false;
    }
  }
}

function openApprovals() {
  approvalsList.replaceChildren();
  approvalsDialog.showModal();
  refreshPendingApprovals();
}

$('#open-approvals').addEventListener('click', openApprovals);
$('#refresh-approvals').addEventListener('click', refreshPendingApprovals);
$('#close-approvals').addEventListener('click', () => approvalsDialog.close());

$('#deactivate-customer').addEventListener('click', async () => {
  if (!window.confirm('Deactivate your account? You will be signed out.')) return;
  setCustomerFormBusy(true);
  customerError.textContent = '';
  try {
    await authRequest('/customers/me/deactivate', {method: 'POST'});
    setToken(null);
    showSignedOut();
    customerDialog.close();
    customerForm.reset();
    showMessage('Account deactivated.');
    const selected = restaurantList.querySelector('[aria-pressed="true"]');
    if (selected) showRestaurant(selected.dataset.id);
  } catch (error) {
    customerError.textContent = error.message;
  } finally {
    setCustomerFormBusy(false);
  }
});

// ---------------------------------------------------------------- cart
function setCartCount(count) {
  const pill = $('#cart-count');
  if (pill.textContent !== String(count)) {
    pill.classList.remove('bump');
    void pill.offsetWidth;
    pill.classList.add('bump');
  }
  pill.textContent = String(count);
  $('#open-cart').setAttribute('aria-label', `Cart, ${count} ${count === 1 ? 'item' : 'items'}`);
}

async function cartAction(path, options, doneMessage) {
  $('#cart-error').textContent = '';
  try {
    const cart = await authRequest(path, options);
    renderCart(cart);
    if (doneMessage) showMessage(doneMessage);
  } catch (error) {
    $('#cart-error').textContent = error.message;
  }
}

function renderCart(cart) {
  const count = cart.items.reduce((total, line) => total + line.quantity, 0);
  setCartCount(count);
  const list = $('#cart-items');
  list.replaceChildren();
  const restaurant = restaurantsById.get(cart.restaurant_id);
  $('#cart-restaurant').textContent = restaurant ? `From ${restaurant.name}` : '';
  if (cart.items.length === 0) {
    const empty = element('div', undefined, 'empty-state');
    const art = element('img');
    art.src = '/ui/baboon.svg';
    art.alt = '';
    art.width = 64;
    art.height = 63;
    empty.append(art, element('p', 'Your cart is empty. Add something from a menu.'));
    list.append(empty);
  }
  for (const line of cart.items) {
    const row = element('div', undefined, 'cart-line');
    const name = element('div');
    name.append(element('strong', line.name),
      element('small', line.available ? `${money(line.unit_price)} each` : 'Sold out or no longer on the menu'));
    const controls = element('div', undefined, 'line-controls');
    const stepper = element('div', undefined, 'stepper');
    const minus = button('', '', 'minus');
    minus.setAttribute('aria-label', `One less ${line.name}`);
    const plus = button('', '', 'plus');
    plus.setAttribute('aria-label', `One more ${line.name}`);
    const quantity = element('output', String(line.quantity));
    quantity.setAttribute('aria-label', 'Quantity');
    const itemPath = `/cart/items/${encodeURIComponent(line.menu_item_id)}`;
    minus.addEventListener('click', () => (line.quantity > 1
      ? cartAction(itemPath, jsonBody('PATCH', {quantity: line.quantity - 1}))
      : cartAction(itemPath, {method: 'DELETE'}, `Removed ${line.name}.`)));
    plus.addEventListener('click', () => cartAction(itemPath, jsonBody('PATCH', {quantity: line.quantity + 1})));
    stepper.append(minus, quantity, plus);
    const remove = button('', 'icon-button remove-line', 'trash');
    remove.setAttribute('aria-label', `Remove ${line.name}`);
    remove.addEventListener('click', () => cartAction(itemPath, {method: 'DELETE'}, `Removed ${line.name}.`));
    controls.append(stepper, remove);
    row.append(name, element('span', money(line.line_total), 'line-total'), controls);
    list.append(row);
  }
  const total = $('#cart-total');
  total.replaceChildren(element('span', 'Total'), element('span', money(cart.total)));
  $('#checkout-fulfillment-field').hidden = cart.items.length === 0;
  if (cart.items.length === 0) $('#checkout-fulfillment').value = 'delivery';
  $('#checkout').disabled = cart.items.length === 0;
  $('#clear-cart').disabled = cart.items.length === 0;
  $('.drawer-foot').hidden = false;
}

async function refreshCart() {
  if (!isCustomer()) return;
  renderCart(await authRequest('/cart'));
}

async function addToCart(restaurantId, item, trigger) {
  if (!getToken()) return askToSignIn('Sign in to add items to your cart.');
  trigger.disabled = true;
  try {
    const cart = await authRequest('/cart/items', jsonBody('POST', {restaurant_id: restaurantId, menu_item_id: item.id, quantity: 1}));
    renderCart(cart);
    showMessage(`Added ${item.name} to your cart.`);
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    trigger.disabled = false;
  }
}

$('#open-cart').addEventListener('click', async () => {
  if (!getToken()) return askToSignIn('Sign in to see your cart.');
  $('#cart-error').textContent = '';
  try {
    await refreshCart();
    cartDialog.showModal();
  } catch (error) {
    showMessage(error.message, true);
  }
});
$('#close-cart').addEventListener('click', () => cartDialog.close());
$('#clear-cart').addEventListener('click', () => cartAction('/cart', {method: 'DELETE'}, 'Cart cleared.'));

$('#checkout').addEventListener('click', async () => {
  const checkout = $('#checkout');
  const fulfillment = $('#checkout-fulfillment');
  checkout.disabled = true;
  fulfillment.disabled = true;
  $('#cart-error').textContent = '';
  try {
    const order = await authRequest('/checkout', jsonBody('POST', {fulfillment_method: fulfillment.value}));
    const destination = order.fulfillment_method === 'pickup'
      ? `Pick up at ${order.pickup_address}.`
      : `Delivery to ${formatDeliveryAddress(order)}.`;
    const done = element('div', undefined, 'success');
    const view = button('View my orders', 'primary', 'receipt');
    view.addEventListener('click', () => { cartDialog.close(); openOrders(); });
    const check = icon('check-circle');
    check.className = 'ph-fill ph-check-circle';
    done.append(check, element('h3', 'Order placed'),
      element('p', `Order ${order.id}, ${money(order.total)}. ${destination}`), view);
    $('#cart-items').replaceChildren(done);
    $('#cart-restaurant').textContent = '';
    $('.drawer-foot').hidden = true;
    fulfillment.value = 'delivery';
    setCartCount(0);
    showMessage('Order placed.');
  } catch (error) {
    $('#cart-error').textContent = error.message;
    checkout.disabled = false;
  } finally {
    fulfillment.disabled = false;
  }
});

// ---------------------------------------------------------------- orders
const ordersList = $('#orders-list');
const ordersRefresh = $('#refresh-orders');
const ordersFeedback = $('#orders-feedback');
let ordersRequest = 0;

const orderPath = order => `/orders/${encodeURIComponent(order.id)}`;
const orderStatusLabel = status => (status || 'placed').replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase());

function formatAddressSnapshot(address) {
  return [address.address, address.city, [address.province, address.postal_code].filter(Boolean).join(' ')]
    .filter(Boolean).join(', ');
}

function formatDeliveryAddress(order) {
  const details = order.checkout_delivery_address_details;
  return details && order.delivery_address === details.address
    ? formatAddressSnapshot(details)
    : order.delivery_address;
}

async function renderDeliveryProgress(order, progress) {
  try {
    const delivery = await authRequest(`${orderPath(order)}/delivery`);
    const driver = delivery.driver_name ? ` · Driver: ${delivery.driver_name}` : '';
    progress.textContent = `Delivery: ${orderStatusLabel(delivery.status)}${driver}`;
  } catch (error) {
    progress.textContent = error.status === 404
      ? order.status === 'ready' ? 'Delivery has not been scheduled yet.' : 'Delivery details are unavailable.'
      : error.message;
    progress.classList.toggle('error', error.status !== 404);
  }
}

function renderOrderCard(order) {
  const card = element('article', undefined, 'order-card');
  card.dataset.orderId = order.id;
  const head = element('header');
  head.append(
    element('span', order.restaurant_name || restaurantsById.get(order.restaurant_id)?.name || order.restaurant_id),
    element('span', money(order.total)),
  );
  const items = element('ul');
  for (const item of order.items) {
    items.append(element('li', `${item.quantity} x ${item.name} at ${money(item.unit_price)}`));
  }
  const placed = new Date(order.created_at);
  const when = Number.isNaN(placed.getTime())
    ? ''
    : placed.toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'});
  const address = element('p', undefined, 'order-address');
  const isPickup = order.fulfillment_method === 'pickup';
  address.append(
    element('strong', isPickup ? 'Pickup address: ' : 'Delivery address: '),
    document.createTextNode((isPickup ? order.pickup_address : formatDeliveryAddress(order)) || 'Unavailable'),
  );
  card.append(
    head,
    items,
    element('span', `Order ${order.id} · ${orderStatusLabel(order.status)}${when ? ` · ${when}` : ''}`, 'order-meta'),
    address,
  );

  if (!isPickup && order.checkout_delivery_address &&
      order.checkout_delivery_address !== order.delivery_address) {
    const original = order.checkout_delivery_address_details
      ? formatAddressSnapshot(order.checkout_delivery_address_details)
      : order.checkout_delivery_address;
    card.append(element('p', `Address at checkout: ${original}`, 'order-address order-meta'));
  }
  if (!isPickup && ['ready', 'out_for_delivery', 'delivered'].includes(order.status)) {
    const progress = element('p', 'Loading delivery progress…', 'order-progress');
    card.append(progress);
    renderDeliveryProgress(order, progress);
  }

  if (order.status === 'placed') {
    const actions = element('fieldset', undefined, 'order-actions');
    if (!isPickup) {
      const edit = button('Change address', 'ghost small', 'map-pin');
      edit.addEventListener('click', () => editOrderAddress(order, card));
      actions.append(edit);
    }
    const cancel = button('Cancel order', 'ghost small danger');
    cancel.addEventListener('click', () => cancelOrder(order, card, actions));
    actions.append(cancel);
    card.append(actions);
  }
  return card;
}

function setOrdersFeedback(message, isError = false) {
  ordersFeedback.textContent = message;
  ordersFeedback.classList.toggle('error', isError);
}

async function cancelOrder(order, card, actions) {
  if (!window.confirm(`Cancel order ${order.id}?`)) return;
  actions.disabled = true;
  setOrdersFeedback('');
  let message;
  let isError = false;
  try {
    const cancelled = await authRequest(`${orderPath(order)}/cancel`, {method: 'POST'});
    card.replaceWith(renderOrderCard(cancelled));
    message = `Order ${order.id} cancelled.`;
  } catch (error) {
    isError = true;
    message = error.message;
    if (error.status !== 409) {
      actions.disabled = false;
      setOrdersFeedback(message, true);
      return;
    }
  }

  try {
    await refreshOrders();
  } catch {
    message += ' Could not refresh orders. Try Refresh.';
    isError = true;
  } finally {
    actions.disabled = false;
  }
  setOrdersFeedback(message, isError);
}

function editOrderAddress(order, card) {
  const form = document.createElement('form');
  form.className = 'order-address-form';
  const label = element('label', undefined, 'order-address-field');
  label.append(element('span', 'New delivery address'));
  const input = document.createElement('input');
  input.type = 'text';
  input.required = true;
  input.value = order.delivery_address;
  label.append(input);

  const error = element('p', undefined, 'error');
  error.setAttribute('role', 'alert');
  const actions = element('div', undefined, 'order-address-actions');
  const save = button('Save address', 'primary small');
  save.type = 'submit';
  const cancel = button('Cancel', 'ghost small');
  cancel.addEventListener('click', () => card.replaceWith(renderOrderCard(order)));
  actions.append(save, cancel);
  form.append(label, error, actions);

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const deliveryAddress = input.value.trim();
    if (!deliveryAddress) {
      error.textContent = 'Enter a delivery address.';
      input.focus();
      return;
    }

    save.disabled = true;
    cancel.disabled = true;
    error.textContent = '';
    try {
      const updatedOrder = await authRequest(
        `${orderPath(order)}/delivery-address`,
        jsonBody('PATCH', {delivery_address: deliveryAddress}),
      );
      card.replaceWith(renderOrderCard(updatedOrder));
      showMessage('Delivery address updated.');
    } catch (requestError) {
      error.textContent = requestError.message;
      save.disabled = false;
      cancel.disabled = false;
      input.focus();
    }
  });

  card.replaceChildren(form);
  input.focus();
  input.select();
}

async function refreshOrders() {
  const requestId = ++ordersRequest;
  ordersRefresh.disabled = true;
  ordersList.setAttribute('aria-busy', 'true');
  try {
    const orders = await authRequest('/customers/me/orders');
    if (requestId !== ordersRequest || !ordersDialog.open) return;
    orders.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
    ordersList.replaceChildren(...(orders.length
      ? orders.map(renderOrderCard)
      : [element('p', 'No orders yet. Your first one will show up here.', 'empty-state')]));
  } finally {
    if (requestId === ordersRequest) {
      ordersRefresh.disabled = false;
      ordersList.removeAttribute('aria-busy');
    }
  }
}

async function refreshOrdersFromButton() {
  setOrdersFeedback('');
  try {
    await refreshOrders();
  } catch (error) {
    setOrdersFeedback(error.message, true);
  }
}

function openOrders() {
  ordersList.replaceChildren();
  ordersDialog.showModal();
  refreshOrdersFromButton();
}

ordersRefresh.addEventListener('click', refreshOrdersFromButton);
$('#open-orders').addEventListener('click', openOrders);
$('#close-orders').addEventListener('click', () => ordersDialog.close());

const reportsContent = $('#reports-content');
const reportsFeedback = $('#reports-feedback');
const reportsRefresh = $('#refresh-reports');
let reportsRequest = 0;

function renderReportSection(title, rows, emptyMessage, renderRow) {
  const section = element('section', undefined, 'report-section');
  section.append(element('h3', title));
  const list = element('div', undefined, 'report-list');
  if (rows.length) {
    rows.forEach(row => list.append(renderRow(row)));
  } else {
    list.append(element('p', emptyMessage, 'order-meta'));
  }
  section.append(list);
  return section;
}

function renderReportCard(title, value, detail) {
  const card = element('article', undefined, 'order-card');
  const header = element('header');
  header.append(element('strong', title), element('span', value));
  card.append(header);
  if (detail) card.append(element('p', detail, 'order-meta'));
  return card;
}

function renderOrderReports(reports) {
  return [
    renderReportSection(
      'Revenue by restaurant',
      reports.revenue_by_restaurant,
      'No delivered-order revenue yet.',
      row => renderReportCard(row.restaurant_id, money(row.revenue)),
    ),
    renderReportSection(
      'Most ordered items',
      reports.most_ordered_items,
      'No delivered items yet.',
      row => renderReportCard(
        row.name,
        `${row.quantity} ordered`,
        `${row.restaurant_id} · ${row.menu_item_id}`,
      ),
    ),
    renderReportSection(
      'Orders by status',
      reports.order_counts_by_status,
      'No orders yet.',
      row => renderReportCard(
        row.status.replaceAll('_', ' '),
        `${row.count} orders`,
      ),
    ),
  ];
}

function setReportsFeedback(message, isError = false) {
  reportsFeedback.textContent = message;
  reportsFeedback.classList.toggle('error', isError);
}

async function refreshReports() {
  const requestId = ++reportsRequest;
  reportsRefresh.disabled = true;
  reportsContent.setAttribute('aria-busy', 'true');
  try {
    const reports = await authRequest('/reports/orders');
    if (requestId !== reportsRequest || !reportsDialog.open) return;
    reportsContent.replaceChildren(...renderOrderReports(reports));
  } finally {
    if (requestId === reportsRequest) {
      reportsRefresh.disabled = false;
      reportsContent.removeAttribute('aria-busy');
    }
  }
}

async function refreshReportsFromButton() {
  setReportsFeedback('');
  try {
    await refreshReports();
  } catch (error) {
    setReportsFeedback(error.message, true);
  }
}

function openReports() {
  reportsContent.replaceChildren();
  reportsDialog.showModal();
  refreshReportsFromButton();
}

reportsRefresh.addEventListener('click', refreshReportsFromButton);
$('#open-reports').addEventListener('click', openReports);
$('#close-reports').addEventListener('click', () => reportsDialog.close());

let deliveryManagementRequest = 0;

function renderOrderManagement(restaurant, container, orders) {
  const panel = element('section', undefined, 'operations-panel');
  panel.append(element('h3', 'Order preparation', 'operations-title'));
  const list = element('div', undefined, 'delivery-management-list');
  const activeOrders = orders
    .filter(order => ['placed', 'preparing', 'ready'].includes(order.status))
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));

  if (activeOrders.length === 0) {
    list.append(element('p', 'No active orders for this restaurant.', 'empty-state'));
  }

  for (const order of activeOrders) {
    const card = element('article', undefined, 'delivery-card');
    const heading = element('header');
    heading.append(
      element('strong', `Order ${order.id}`),
      element('span', orderStatusLabel(order.status)),
    );
    const itemSummary = order.items
      .map(item => `${item.quantity} x ${item.name}`)
      .join(', ');
    card.append(
      heading,
      element('p', itemSummary, 'order-address'),
      element('p', `${order.fulfillment_method === 'pickup' ? 'Pickup' : 'Delivery'} · ${money(order.total)}`, 'order-meta'),
    );

    const nextStatus = order.status === 'placed'
      ? 'preparing'
      : order.status === 'preparing' ? 'ready' : null;
    if (nextStatus) {
      const advance = button(
        nextStatus === 'preparing' ? 'Start preparing' : 'Mark ready',
        'primary small',
        nextStatus === 'preparing' ? 'cooking-pot' : 'check',
      );
      advance.addEventListener('click', async () => {
        advance.disabled = true;
        try {
          await authRequest(
            `${orderPath(order)}/status`,
            jsonBody('PATCH', {status: nextStatus}),
          );
          showMessage(`Order ${order.id} is now ${orderStatusLabel(nextStatus).toLowerCase()}.`);
          await refreshDeliveryManagement(restaurant, container);
        } catch (error) {
          showMessage(error.message, true);
          advance.disabled = false;
        }
      });
      card.append(advance);
    }
    list.append(card);
  }
  panel.append(list);
  return panel;
}

function renderDeliveryManagement(restaurant, container, orders, deliveries, drivers) {
  const deliveriesByOrder = new Map(deliveries.map(delivery => [delivery.order_id, delivery]));
  const panel = element('section', undefined, 'operations-panel');
  panel.append(element('h3', 'Delivery assignments', 'operations-title'));
  const list = element('div', undefined, 'delivery-management-list');
  const relevantOrders = orders.filter(order =>
    order.fulfillment_method !== 'pickup'
    && (deliveriesByOrder.has(order.id) || order.status === 'ready'));

  if (relevantOrders.length === 0) {
    list.append(element('p', 'No delivery orders are ready to manage yet.', 'empty-state'));
  }

  for (const order of relevantOrders) {
    const delivery = deliveriesByOrder.get(order.id);
    const card = element('article', undefined, 'delivery-card');
    const heading = element('header');
    heading.append(
      element('strong', `Order ${order.id}`),
      element('span', delivery ? orderStatusLabel(delivery.status) : 'Ready for delivery'),
    );
    card.append(
      heading,
      element('p', delivery?.delivery_address || formatDeliveryAddress(order), 'order-address'),
    );

    if (!delivery) {
      const create = button('Schedule delivery', 'primary small', 'map-pin');
      create.addEventListener('click', async () => {
        create.disabled = true;
        try {
          await authRequest(`${orderPath(order)}/delivery`, {method: 'POST'});
          showMessage(`Delivery scheduled for order ${order.id}.`);
          await refreshDeliveryManagement(restaurant, container);
        } catch (error) {
          showMessage(error.message, true);
          create.disabled = false;
        }
      });
      card.append(create);
    } else {
      const driverName = delivery.assigned_driver?.name || 'Not assigned';
      card.append(element('p', `Driver: ${driverName}`, 'order-meta'));
      const actions = element('div', undefined, 'delivery-actions');

      if (['pending', 'assigned'].includes(delivery.status)) {
        const driverSelect = document.createElement('select');
        driverSelect.setAttribute('aria-label', `Driver for order ${order.id}`);
        driverSelect.append(new Option('Choose a driver', ''));
        for (const driver of drivers) {
          driverSelect.append(new Option(driver.name, driver.user_id));
        }
        if (delivery.assigned_driver) {
          driverSelect.value = delivery.assigned_driver.user_id;
        }
        const assign = button(delivery.assigned_driver ? 'Change driver' : 'Assign driver', 'ghost small');
        assign.disabled = drivers.length === 0;
        assign.addEventListener('click', async () => {
          if (!driverSelect.value) {
            showMessage('Choose a driver first.', true);
            driverSelect.focus();
            return;
          }
          assign.disabled = true;
          try {
            await authRequest(
              `/deliveries/${encodeURIComponent(delivery.id)}/driver`,
              jsonBody('PATCH', {driver_id: driverSelect.value}),
            );
            showMessage(`Driver assigned to order ${order.id}.`);
            await refreshDeliveryManagement(restaurant, container);
          } catch (error) {
            showMessage(error.message, true);
            assign.disabled = false;
          }
        });
        actions.append(driverSelect, assign);
        if (drivers.length === 0) {
          card.append(element('p', 'No active drivers are assigned to this restaurant.', 'order-meta'));
        }
      }

      const nextStatus = delivery.status === 'assigned'
        ? 'out_for_delivery'
        : delivery.status === 'out_for_delivery' ? 'delivered' : null;
      if (nextStatus) {
        const update = button(
          nextStatus === 'delivered' ? 'Mark delivered' : 'Dispatch delivery',
          'primary small',
          nextStatus === 'delivered' ? 'check' : 'bicycle',
        );
        update.addEventListener('click', async () => {
          update.disabled = true;
          try {
            await authRequest(
              `/deliveries/${encodeURIComponent(delivery.id)}/status`,
              jsonBody('PATCH', {status: nextStatus}),
            );
            showMessage(`Order ${order.id} is ${orderStatusLabel(nextStatus).toLowerCase()}.`);
            await refreshDeliveryManagement(restaurant, container);
          } catch (error) {
            showMessage(error.message, true);
            update.disabled = false;
          }
        });
        actions.append(update);
      }
      if (actions.childElementCount) card.append(actions);
    }
    list.append(card);
  }
  panel.append(list);
  container.replaceChildren(
    renderOrderManagement(restaurant, container, orders),
    panel,
  );
}

async function refreshDeliveryManagement(restaurant, container) {
  const requestId = ++deliveryManagementRequest;
  const refresh = container.previousElementSibling?.querySelector('[data-refresh-deliveries]');
  if (refresh) refresh.disabled = true;
  container.setAttribute('aria-busy', 'true');
  try {
    const restaurantPath = `/restaurants/${encodeURIComponent(restaurant.id)}`;
    const [orders, deliveries, drivers] = await Promise.all([
      authRequest(`${restaurantPath}/orders`),
      authRequest(`${restaurantPath}/deliveries`),
      authRequest(`${restaurantPath}/delivery-drivers`),
    ]);
    if (requestId !== deliveryManagementRequest || !container.isConnected) return;
    renderDeliveryManagement(restaurant, container, orders, deliveries, drivers);
  } catch (error) {
    if (requestId === deliveryManagementRequest && container.isConnected) {
      container.replaceChildren(element('p', error.message, 'error'));
    }
  } finally {
    if (requestId === deliveryManagementRequest && container.isConnected) {
      container.removeAttribute('aria-busy');
      if (refresh) refresh.disabled = false;
    }
  }
}

// Close drawers and modals when the backdrop is clicked.
for (const dialog of [
  cartDialog,
  ordersDialog,
  reportsDialog,
  approvalsDialog,
  loginDialog,
  editor,
  menuItemEditor,
  customerDeactivationDialog,
  specialtyDialog,
]) {
  dialog.addEventListener('click', event => {
    const saving = (dialog === editor && $('#save-restaurant').disabled)
      || (dialog === menuItemEditor && $('#save-menu-item').disabled)
      || (dialog === customerDeactivationDialog && $('#deactivate-customer').disabled)
      || (dialog === specialtyDialog && $('#submit-specialty').disabled);
    if (event.target === dialog && !saving) dialog.close();
  });
}

// ---------------------------------------------------------------- restaurants
const CUISINE_ICONS = [
  [/mex|taco/i, 'pepper'], [/japan|sushi|seafood|fish/i, 'fish'], [/ital|pizza/i, 'pizza'],
  [/burger|american|grill/i, 'hamburger'], [/cafe|coffee|bakery/i, 'coffee'],
  [/chin|thai|viet|korea|asian|ramen|noodle/i, 'bowl-food'], [/indian|curry/i, 'cooking-pot'],
  [/dessert|ice cream|sweet/i, 'ice-cream'],
];

function cuisineIcon(cuisine) {
  const match = CUISINE_ICONS.find(([pattern]) => pattern.test(cuisine || ''));
  return match ? match[1] : 'fork-knife';
}

function statusBadge(isOpen) {
  return element('span', isOpen ? 'Open' : 'Closed', isOpen ? 'badge' : 'badge closed');
}

function emptyDetails() {
  const empty = element('div', undefined, 'empty-state');
  const art = element('img');
  art.src = '/ui/baboon.svg';
  art.alt = '';
  art.width = 72;
  art.height = 71;
  empty.append(art, element('p', 'Pick a restaurant to see its menu.'));
  details.replaceChildren(empty);
}

async function loadRestaurants() {
  const currentRequest = ++listRequest;
  ++detailRequest;
  emptyDetails();
  restaurantList.replaceChildren(...Array.from({length: 4}, () => element('div', undefined, 'skeleton')));
  restaurantList.setAttribute('aria-busy', 'true');
  $('#count').textContent = '';
  const params = new URLSearchParams();
  for (const [name, value] of new FormData(filters)) {
    if (value.trim() !== '') params.set(name, value.trim());
  }
  try {
    const restaurants = await request(`/restaurants?${params}`);
    if (currentRequest !== listRequest) return;
    restaurantList.replaceChildren();
    $('#count').textContent = `${restaurants.length} found`;
    if (restaurants.length === 0) {
      restaurantList.append(element('p', 'No restaurants match. Try clearing your filters.', 'empty-state'));
    }
    restaurants.forEach((restaurant, index) => {
      restaurantsById.set(restaurant.id, restaurant);
      const card = element('button', undefined, 'restaurant-card');
      card.type = 'button';
      card.dataset.id = restaurant.id;
      card.style.setProperty('--i', index);
      card.setAttribute('aria-pressed', 'false');
      const tile = element('span', undefined, 'cuisine-tile');
      tile.append(icon(cuisineIcon(restaurant.cuisine)));
      const text = element('span');
      text.append(element('strong', restaurant.name), element('small', `${restaurant.cuisine}, ${restaurant.location}`));
      card.append(tile, text, statusBadge(restaurant.isOpen));
      card.addEventListener('click', () => showRestaurant(restaurant.id));
      restaurantList.append(card);
    });
  } catch (error) {
    if (currentRequest !== listRequest) return;
    restaurantList.replaceChildren(element('p', error.message, 'error'));
  } finally {
    if (currentRequest === listRequest) restaurantList.removeAttribute('aria-busy');
  }
}

function menuItemCard(restaurant, item, index, path) {
  const card = element('article', undefined, item.availability ? 'menu-item' : 'menu-item unavailable');
  card.style.setProperty('--i', index);
  const top = element('div', undefined, 'menu-item-top');
  top.append(element('strong', item.name), element('span', money(item.price), 'item-price'));
  const actions = element('div', undefined, 'menu-item-actions');
  if (!item.availability) actions.append(element('span', 'Sold out', 'badge sold-out'));
  if (item.availability && !isStaff()) {
    const add = button('Add', 'primary', 'plus');
    add.setAttribute('aria-label', `Add ${item.name} to cart`);
    add.addEventListener('click', () => addToCart(restaurant.id, item, add));
    actions.append(add);
  }
  const itemDetails = element('p', undefined, 'item-details');
  itemDetails.hidden = true;
  const more = button('Details', 'ghost', 'info');
  more.addEventListener('click', async () => {
    more.disabled = true;
    itemDetails.hidden = false;
    itemDetails.textContent = 'Loading item...';
    try {
      const fullItem = await request(`${path}/menu/${encodeURIComponent(item.id)}`);
      itemDetails.textContent = `${fullItem.name}, ${money(fullItem.price)}. ${fullItem.availability ? 'Available to order.' : 'Sold out right now.'}`;
    } catch (error) {
      itemDetails.textContent = error.message;
    } finally {
      more.disabled = false;
    }
  });
  actions.append(more);
  if (canManage(restaurant)) {
    const toggle = button(item.availability ? 'Mark sold out' : 'Mark available', 'ghost', item.availability ? 'prohibit' : 'check');
    toggle.addEventListener('click', async () => {
      toggle.disabled = true;
      try {
        await authRequest(`${path}/menu/${encodeURIComponent(item.id)}`, jsonBody('PATCH', {availability: !item.availability}));
        showMessage(`${item.name} is now ${item.availability ? 'sold out' : 'available'}.`);
        showRestaurant(restaurant.id);
      } catch (error) {
        showMessage(error.message, true);
        toggle.disabled = false;
      }
    });
    actions.append(toggle);
    const remove = button('Delete', 'ghost', 'trash');
    remove.addEventListener('click', async () => {
      if (!window.confirm(`Delete ${item.name} from this menu?`)) return;
      remove.disabled = true;
      try {
        await authRequest(`${path}/menu/${encodeURIComponent(item.id)}`, {method: 'DELETE'});
        showMessage(`${item.name} was removed from the menu.`);
        await showRestaurant(restaurant.id);
      } catch (error) {
        showMessage(error.message, true);
        remove.disabled = false;
      }
    });
    actions.append(remove);
  }
  card.append(top, element('p', item.description), actions, itemDetails);
  return card;
}

async function showRestaurant(id) {
  const currentRequest = ++detailRequest;
  details.replaceChildren(element('div', undefined, 'skeleton'));
  for (const card of restaurantList.querySelectorAll('.restaurant-card')) {
    card.setAttribute('aria-pressed', String(card.dataset.id === id));
  }
  const path = `/restaurants/${encodeURIComponent(id)}`;
  try {
    const restaurant = await request(path);
    if (currentRequest !== detailRequest) return;
    restaurantsById.set(restaurant.id, restaurant);
    const head = element('div', undefined, 'detail-head');
    const title = element('div');
    const heading = element('h2', restaurant.name);
    heading.tabIndex = -1;
    title.append(heading);
    head.append(title);
    if (canManage(restaurant)) {
      const edit = button('Edit', 'ghost small', 'pencil-simple');
      edit.addEventListener('click', () => openEditor(restaurant));
      head.append(edit);
    }
    const meta = element('div', undefined, 'detail-meta');
    for (const [iconName, text] of [[cuisineIcon(restaurant.cuisine), restaurant.cuisine],
      ['map-pin', `${restaurant.address}, ${restaurant.postal_code}`], ['clock', restaurant.opening_hours]]) {
      const part = element('span');
      part.append(icon(iconName), document.createTextNode(text));
      meta.append(part);
    }
    meta.prepend(statusBadge(restaurant.isOpen));
    const menu = element('div', undefined, 'menu-grid');
    menu.append(element('div', undefined, 'skeleton'), element('div', undefined, 'skeleton'));
    const menuHeading = element('div', undefined, 'menu-heading');
    menuHeading.append(element('h3', 'Menu', 'menu-title'));
    if (canManage(restaurant)) {
      const addMenuItem = button('Add menu item', 'primary small', 'plus');
      addMenuItem.addEventListener('click', () => openMenuItemEditor(restaurant.id));
      menuHeading.append(addMenuItem);
    }
    const content = [head, meta, menuHeading, menu];
    let deliveryManagement = null;
    if (canManageDeliveries(restaurant)) {
      const deliveryHeading = element('div', undefined, 'menu-heading delivery-management-heading');
      deliveryHeading.append(element('h3', 'Orders & deliveries', 'menu-title'));
      const refreshDeliveries = button('Refresh', 'ghost small', 'arrow-clockwise');
      refreshDeliveries.dataset.refreshDeliveries = 'true';
      deliveryHeading.append(refreshDeliveries);
      deliveryManagement = element('section', undefined, 'delivery-management');
      deliveryManagement.setAttribute('aria-label', 'Restaurant orders and deliveries');
      deliveryManagement.append(element('p', 'Loading deliveries…', 'order-meta'));
      refreshDeliveries.addEventListener('click', () =>
        refreshDeliveryManagement(restaurant, deliveryManagement));
      content.push(deliveryHeading, deliveryManagement);
    }
    details.replaceChildren(...content);
    if (deliveryManagement) {
      refreshDeliveryManagement(restaurant, deliveryManagement);
    }
    if (window.matchMedia('(max-width: 820px)').matches) details.scrollIntoView({block: 'start'});
    try {
      const items = await request(`${path}/menu`);
      if (currentRequest !== detailRequest) return;
      menu.replaceChildren();
      if (items.length === 0) menu.append(element('p', 'No menu items yet.', 'empty-state'));
      items.forEach((item, index) => menu.append(menuItemCard(restaurant, item, index, path)));
    } catch (error) {
      if (currentRequest !== detailRequest) return;
      menu.replaceChildren(element('p', error.status === 404 ? 'No menu items yet.' : error.message, error.status === 404 ? 'empty-state' : 'error'));
    }
  } catch (error) {
    if (currentRequest === detailRequest) details.replaceChildren(element('p', error.message, 'error'));
  }
}

// ---------------------------------------------------------------- restaurant editor (owners and admins)
function openEditor(restaurant = null) {
  editingId = restaurant ? restaurant.id : null;
  restaurantForm.reset();
  $('#editor-title').textContent = restaurant ? 'Edit restaurant' : 'Add restaurant';
  $('#form-error').textContent = '';
  if (restaurant) {
    for (const name of ['name', 'cuisine', 'location', 'address', 'postal_code', 'opening_hours']) {
      restaurantForm.elements[name].value = restaurant[name];
    }
    restaurantForm.elements.isOpen.checked = restaurant.isOpen;
  }
  editor.showModal();
}

function openMenuItemEditor(restaurantId) {
  menuRestaurantId = restaurantId;
  menuItemForm.reset();
  menuItemForm.elements.availability.checked = true;
  $('#menu-item-error').textContent = '';
  menuItemEditor.showModal();
}

menuItemForm.addEventListener('submit', async event => {
  event.preventDefault();
  const save = $('#save-menu-item');
  save.disabled = true;
  $('#menu-item-error').textContent = '';
  try {
    await authRequest(`/restaurants/${encodeURIComponent(menuRestaurantId)}/menu`, jsonBody('POST', {
      restaurant_id: menuRestaurantId,
      name: menuItemForm.elements.name.value.trim(),
      description: menuItemForm.elements.description.value.trim(),
      price: Number(menuItemForm.elements.price.value),
      availability: menuItemForm.elements.availability.checked,
    }));
    menuItemEditor.close();
    showMessage('Menu item added.');
    await showRestaurant(menuRestaurantId);
  } catch (error) {
    $('#menu-item-error').textContent = error.message;
  } finally {
    save.disabled = false;
  }
});

$('#close-menu-item-editor').addEventListener('click', () => menuItemEditor.close());
menuItemEditor.addEventListener('cancel', event => {
  if ($('#save-menu-item').disabled) event.preventDefault();
});

$('#open-customer-management').addEventListener('click', () => {
  customerDeactivationForm.reset();
  $('#customer-deactivation-error').textContent = '';
  customerDeactivationDialog.showModal();
});

customerDeactivationForm.addEventListener('submit', async event => {
  event.preventDefault();
  const customerId = customerDeactivationForm.elements.customer_id.value.trim();
  if (!customerId) {
    $('#customer-deactivation-error').textContent = 'Enter a customer ID.';
    return;
  }
  if (!window.confirm(`Deactivate customer ${customerId}?`)) return;

  const deactivate = $('#deactivate-customer');
  deactivate.disabled = true;
  $('#customer-deactivation-error').textContent = '';
  try {
    const params = new URLSearchParams({
      reason_for_deactivation: customerDeactivationForm.elements.reason.value.trim(),
    });
    await authRequest(
      `/customers/${encodeURIComponent(customerId)}/deactivate?${params}`,
      {method: 'POST'},
    );
    customerDeactivationDialog.close();
    showMessage(`Customer ${customerId} deactivated.`);
  } catch (error) {
    $('#customer-deactivation-error').textContent = error.message;
  } finally {
    deactivate.disabled = false;
  }
});

$('#close-customer-deactivation').addEventListener('click', () => customerDeactivationDialog.close());
customerDeactivationDialog.addEventListener('cancel', event => {
  if ($('#deactivate-customer').disabled) event.preventDefault();
});

restaurantForm.addEventListener('submit', async event => {
  event.preventDefault();
  const payload = {};
  for (const name of ['name', 'cuisine', 'location', 'address', 'postal_code', 'opening_hours']) {
    payload[name] = restaurantForm.elements[name].value.trim();
    if (!payload[name]) {
      $('#form-error').textContent = 'Please fill in every text field.';
      return;
    }
  }
  payload.postal_code = payload.postal_code.toUpperCase();
  if (!/^[A-Z]\d[A-Z] \d[A-Z]\d$/.test(payload.postal_code)) {
    $('#form-error').textContent = 'Postal code must use the format A1A 1A1.';
    return;
  }
  payload.isOpen = restaurantForm.elements.isOpen.checked;
  const save = $('#save-restaurant');
  const close = $('#close-editor');
  save.disabled = true;
  close.disabled = true;
  $('#form-error').textContent = '';
  try {
    const path = editingId ? `/restaurants/${encodeURIComponent(editingId)}` : '/restaurants';
    const saved = await authRequest(path, jsonBody(editingId ? 'PUT' : 'POST', payload));
    editor.close();
    // Clear filters without triggering the Clear button's reload handler.
    for (const name of ['search', 'cuisine', 'location', 'is_open']) filters.elements[name].value = '';
    await loadRestaurants();
    await showRestaurant(saved.id);
    showMessage('Restaurant saved.');
  } catch (error) {
    $('#form-error').textContent = error.message;
  } finally {
    save.disabled = false;
    close.disabled = false;
  }
});

filters.addEventListener('submit', event => { event.preventDefault(); loadRestaurants(); });
filters.addEventListener('reset', () => { setTimeout(loadRestaurants, 0); });
$('#create-restaurant').addEventListener('click', () => openEditor());
$('#close-editor').addEventListener('click', () => editor.close());
editor.addEventListener('cancel', event => {
  if ($('#save-restaurant').disabled) event.preventDefault();
});

// ---------------------------------------------------------------- hero baboon looks at the cursor
// Sets --look-x / --look-y (-1..1) once per frame; CSS turns them into a head tilt and pupil shift.
// Skipped for reduced motion and touch-only devices.
(() => {
  const baboon = $('#hero-baboon');
  const stillPlease = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    || !window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (!baboon || stillPlease) return;
  let pointer = null;
  let frame = 0;
  const clamp = value => Math.max(-1, Math.min(1, value));
  const update = () => {
    frame = 0;
    if (!pointer) {
      baboon.style.setProperty('--look-x', 0);
      baboon.style.setProperty('--look-y', 0);
      return;
    }
    const box = baboon.getBoundingClientRect();
    const reach = Math.max(window.innerWidth, window.innerHeight) / 2;
    baboon.style.setProperty('--look-x', clamp((pointer.x - (box.left + box.width / 2)) / reach).toFixed(3));
    baboon.style.setProperty('--look-y', clamp((pointer.y - (box.top + box.height * 0.42)) / reach).toFixed(3));
  };
  const schedule = () => { if (!frame) frame = requestAnimationFrame(update); };
  window.addEventListener('pointermove', event => { pointer = {x: event.clientX, y: event.clientY}; schedule(); }, {passive: true});
  document.documentElement.addEventListener('pointerleave', () => { pointer = null; schedule(); });
})();

loadRestaurants();
refreshAccount();
