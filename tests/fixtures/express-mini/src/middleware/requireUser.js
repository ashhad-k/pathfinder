/** Refuses a request that carries no user id. */
function requireUser(req, res, next) {
  const id = req.header('x-user-id');
  if (!id) return res.status(401).json({ error: 'sign in first' });
  req.userId = id;
  next();
}

module.exports = { requireUser };
