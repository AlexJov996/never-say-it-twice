exports.createUser = async (db, body) => db.users.insert({ name: body.name, email: body.email });
