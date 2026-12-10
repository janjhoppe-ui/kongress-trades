// Erzeugt src/page.js aus public/index.html, damit der Worker die Seite selbst ausliefert.
const fs = require('fs');
const html = fs.readFileSync(__dirname + '/public/index.html', 'utf8');
fs.writeFileSync(__dirname + '/src/page.js', 'export default ' + JSON.stringify(html) + ';\n');
