/**
 * The app is one HTML file for every address, so the page title, description, canonical link and robots tag are set here
 * on each route change. Only the pages below are meant to appear in Google; every other route (sign-in, the customer app,
 * Pro and admin screens) is marked noindex. Google runs this script when it renders the page.
 */
const SITE = "https://app.tezhelp.com";
const HOME = { title: "TezHelp | The smart way to do laundry in Gurugram", desc: "Book a verified Laundry Pro near you in Gurugram. Free pickup and delivery on orders of Rs 345 or more, wash and fold or wash and iron by the kilo, back by 8 pm the next day or the same day with Express.", canon: "/" };
const PAGES: Record<string, { title: string; desc: string; canon: string }> = {
  "/": HOME,
  "/welcome": HOME,
  "/pros": { title: "Become a Laundry Pro | TezHelp Gurugram", desc: "Wash clothes for people in your own area and get paid per kilo. Joining TezHelp is free. See the rates, how an order works and what you need before you apply.", canon: "/pros" },
};

function tag(selector: string, make: () => HTMLElement): HTMLElement {
  let el = document.head.querySelector(selector) as HTMLElement | null;
  if (!el) { el = make(); document.head.appendChild(el); }
  return el;
}
const meta = (name: string) => tag(`meta[name="${name}"]`, () => { const m = document.createElement("meta"); m.setAttribute("name", name); return m; });

export function setSeo(rawPath: string) {
  if (typeof document === "undefined") return;
  const path = rawPath.length > 1 ? rawPath.replace(/\/+$/, "") : rawPath;
  const page = PAGES[path];
  if (page) {
    document.title = page.title;
    meta("description").setAttribute("content", page.desc);
    meta("robots").setAttribute("content", "index,follow");
    tag('link[rel="canonical"]', () => { const l = document.createElement("link"); l.setAttribute("rel", "canonical"); return l; }).setAttribute("href", SITE + page.canon);
  } else {
    meta("robots").setAttribute("content", "noindex,nofollow");
    document.head.querySelector('link[rel="canonical"]')?.remove();
  }
}
