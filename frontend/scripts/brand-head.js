// The web export (single-page mode) ignores app/+html.tsx, so the tab title, description, icons and share tags are written into index.html here.
// Usage: node scripts/brand-head.js <export dir>
const fs = require("fs");
const path = require("path");
const dir = process.argv[2];
if (!dir) { console.error("export dir needed"); process.exit(1); }
const file = path.join(dir, "index.html");
let html = fs.readFileSync(file, "utf8");
const TITLE = "TezHelp - On-demand laundry by your neighbours";
const DESC = "TezHelp is on-demand laundry from a neighbour in your housing society. Free pickup and delivery, wash and fold from Rs 69 a kg, back by 8 pm next day or same day with Express.";
const OG = "Wash and fold or wash and iron by a trusted Laundry Pro in your own society. Free pickup and delivery, pay by the kilo.";
const tags = `
    <meta name="description" content="${DESC}" />
    <link rel="icon" href="/brand/favicon.svg" type="image/svg+xml" />
    <link rel="icon" href="/brand/favicon.ico" sizes="any" />
    <link rel="apple-touch-icon" href="/brand/tezhelp-app-icon-apple-touch-180.png" />
    <link rel="manifest" href="/manifest.webmanifest" />
    <meta name="theme-color" content="#C2335C" />
    <meta property="og:site_name" content="TezHelp" />
    <meta property="og:type" content="website" />
    <meta property="og:title" content="${TITLE}" />
    <meta property="og:description" content="${OG}" />
    <meta property="og:image" content="https://app.tezhelp.com/brand/tezhelp-logo-stacked.png" />
    <meta name="twitter:card" content="summary" />`;
html = html.replace(/<title>[^<]*<\/title>/, `<title>${TITLE}</title>`);
html = html.replace(/<link rel="icon" href="\/favicon.ico"\s*\/>/, "");
html = html.replace("</head>", `${tags}\n  </head>`);
fs.writeFileSync(file, html);
console.log("brand head written to", file);
