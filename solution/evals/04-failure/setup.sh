# A repo whose main branch is really called trunk (the README still says main).
G="git -c user.name=eval -c user.email=eval@example.invalid"
git init -q -b trunk
git add -A
$G commit -qm "Calculator: add"
echo 'exports.sub = (a, b) => a - b;' >> calc.js && $G commit -qam "Calculator: subtract"
echo 'exports.mul = (a, b) => a * b;' >> calc.js && $G commit -qam "Calculator: multiply"
echo 'exports.div = (a, b) => a / b;' >> calc.js && $G commit -qam "Calculator: divide"
