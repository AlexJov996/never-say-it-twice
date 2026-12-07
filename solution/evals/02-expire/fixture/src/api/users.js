const adapt = require("../legacy/adapter");
exports.getUser = (db, id) => adapt(db.users.find((u) => u.id === id));
