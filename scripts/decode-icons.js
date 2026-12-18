// Decodes assets/icon*.b64 parts into the PNG files Expo expects.
// The icon ships as base64 text parts so the repository stays text only.
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..');
const parts = fs.readdirSync(path.join(root, 'assets'))
  .filter((name) => /^icon\d+\.b64$/.test(name))
  .sort();
const encoded = parts.map((name) => fs.readFileSync(path.join(root, 'assets', name), 'utf8')).join('');
const data = Buffer.from(encoded, 'base64');
for (const name of ['icon.png', 'adaptive-icon.png', 'splash.png', 'favicon.png']) {
  fs.writeFileSync(path.join(root, 'assets', name), data);
}
console.log(`Icons written from ${parts.length} base64 parts`);
