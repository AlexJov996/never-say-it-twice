// Old mobile app adapter: maps the v1 user shape to the current one.
module.exports = (user) => ({ id: user.id, name: user.fullName });
