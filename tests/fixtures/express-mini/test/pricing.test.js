const assert = require('assert');
const { priceOf } = require('../src/services/pricing');

assert.strictEqual(priceOf([{ price: 10 }]), 14.5);
assert.strictEqual(priceOf([{ price: 60 }]), 60);
