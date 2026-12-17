const { priceOf } = require('./pricing');
const { emit } = require('./events');

const store = new Map();

/** Orders placed by one user, newest first. */
function listOrders(userId) {
  return (store.get(userId) || []).slice().reverse();
}

/** Prices the items, stores the order and announces it. */
function placeOrder(userId, items) {
  if (!items.length) throw new Error('an order needs at least one item');
  const order = { id: Date.now(), items, total: priceOf(items) };
  store.set(userId, (store.get(userId) || []).concat(order));
  emit('order.placed', { userId, orderId: order.id });
  return order;
}

module.exports = { listOrders, placeOrder };
