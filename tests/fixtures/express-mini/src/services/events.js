const { EventEmitter } = require('events');

const bus = new EventEmitter();

function emit(type, payload) {
  bus.emit(type, payload);
}

bus.on('order.placed', (payload) => {
  console.log('order placed', payload.orderId);
});

module.exports = { emit, bus };
