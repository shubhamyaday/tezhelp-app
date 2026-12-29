// The web export (single-page mode) ignores app/+html.tsx, so the tab title, description, icons and share tags are written into index.html here.
// Usage: node scripts/brand-head.js <export dir>
const fs = require("fs");
const path = require("path");
const dir = process.argv[2];
if (!dir) { console.error("export dir needed"); process.exit(1); }
const file = path.join(dir, "index.html");
let html = fs.readFileSync(file, "utf8");
const TITLE = "TezHelp | The smart way to do laundry in Gurugram";
const DESC = "The smart way to do laundry. Book a verified Laundry Pro near you in Gurugram. Free pickup and delivery, wash and fold from Rs 69 a kg, back by 8 pm next day or same day with Express.";
const OG = "Wash and fold Rs 69 a kg, ironing by the piece, Tez ironing back in 120 minutes. Free pickup and delivery in Gurugram. Book a verified Laundry Pro.";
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
    <meta property="og:url" content="https://app.tezhelp.com/" />
    <meta property="og:image" content="https://app.tezhelp.com/brand/tezhelp-share-1200x600.jpg" />
    <meta property="og:image:type" content="image/jpeg" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="600" />
    <meta property="og:image:alt" content="TezHelp: your laundry back by 8 pm the next day. Wash and fold Rs 69 a kg, wash and iron Rs 109 a kg, ironing Rs 12 a piece, Tez ironing back in 120 minutes." />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="${TITLE}" />
    <meta name="twitter:description" content="${OG}" />
    <meta name="twitter:image" content="https://app.tezhelp.com/brand/tezhelp-share-1200x600.jpg" />`;
const NOSCRIPT = `<noscript><h1>TezHelp: the smart way to do laundry in Gurugram</h1><p>${DESC}</p><h2>How it works</h2><ol><li>Book a pickup: choose wash and fold or wash and iron, a rough weight and a time.</li><li>A verified Laundry Pro from your area collects your clothes. Pickup is free.</li><li>They weigh your dry clothes on a scale and send you a photo. You pay for the real weight.</li><li>Clean clothes are back by 8 pm the next day, or the same day with Express.</li></ol><p>Enter your pincode on the home page to see if a Laundry Pro works in your area. Please turn on JavaScript to use the app.</p><p><a href="/">Home</a> · <a href="/pros">Become a Laundry Pro</a> · <a href="/privacy.html">Privacy Policy</a> · <a href="/terms.html">Terms of Service</a> · <a href="/refund.html">Refund Policy</a></p></noscript>`;
html = html.replace(/<noscript>[\s\S]*?<\/noscript>/, NOSCRIPT);
html = html.replace(/<title>[^<]*<\/title>/, `<title>${TITLE}</title>`);
html = html.replace(/<link rel="icon" href="\/favicon.ico"\s*\/>/, "");
html = html.replace("</head>", `${tags}\n  </head>`);
fs.writeFileSync(file, html);
console.log("brand head written to", file);

// "Disallow: /pro" would also block /pros (robots rules match the start of the address), so the Pro app is blocked as /pro/ and /pro only.
fs.writeFileSync(path.join(dir, "robots.txt"), "User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /pro/\nDisallow: /pro$\nDisallow: /home\nDisallow: /orders\nDisallow: /auth\nSitemap: https://app.tezhelp.com/sitemap.xml\n");
fs.writeFileSync(path.join(dir, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n  <url><loc>https://app.tezhelp.com/</loc></url>\n  <url><loc>https://app.tezhelp.com/pros</loc></url>\n  <url><loc>https://app.tezhelp.com/privacy.html</loc></url>\n  <url><loc>https://app.tezhelp.com/terms.html</loc></url>\n  <url><loc>https://app.tezhelp.com/refund.html</loc></url>\n</urlset>\n`);
console.log("robots.txt and sitemap.xml written");

// The legal pages are plain HTML. Publish them at /privacy.html, /terms.html and /refund.html (what the app links to) and under /legal/ too.
const legalSrc = path.join(__dirname, "..", "..", "legal");
if (fs.existsSync(legalSrc)) {
  fs.mkdirSync(path.join(dir, "legal"), { recursive: true });
  for (const f of fs.readdirSync(legalSrc).filter((x) => x.endsWith(".html"))) {
    fs.copyFileSync(path.join(legalSrc, f), path.join(dir, f));
    fs.copyFileSync(path.join(legalSrc, f), path.join(dir, "legal", f));
  }
  console.log("legal pages published");
}
