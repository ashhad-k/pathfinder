const FREE_SHIPPING_FROM = 50;
const SHIPPING = 4.5;

/** Sum of the items plus shipping, which is free from 50 upwards. */
function priceOf(items) {
  const goods = items.reduce((sum, item) => sum + item.price * (item.qty || 1), 0);
  return goods >= FREE_SHIPPING_FROM ? goods : goods + SHIPPING;
}

module.exports = { priceOf, FREE_SHIPPING_FROM };
