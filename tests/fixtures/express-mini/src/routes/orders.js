const { Router } = require('express');
const { requireUser } = require('../middleware/requireUser');
const { listOrders, placeOrder } = require('../services/orders');

const router = Router();

router.get('/', requireUser, (req, res) => res.json(listOrders(req.userId)));

router.post('/', requireUser, (req, res) => {
  const order = placeOrder(req.userId, req.body.items || []);
  res.status(201).json(order);
});

module.exports = router;
