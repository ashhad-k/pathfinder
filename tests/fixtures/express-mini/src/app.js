const express = require('express');
const orders = require('./routes/orders');
const health = require('./routes/health');

const app = express();
app.use(express.json());
app.use('/health', health);
app.use('/orders', orders);

module.exports = app;
