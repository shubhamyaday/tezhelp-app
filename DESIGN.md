# TezHelp design system

Built on the token structure of Meta's Astryx (semantic colour roles, tinted surfaces, one theme file). Astryx's components are web-only React and cannot run in this Expo app, so the pieces below are our own.

## Colour (src/theme.ts, `palette` and the roles in `light`)
| Colour | Use |
|---|---|
| Raspberry `#C2335C` | Brand: buttons, links, logo, hero highlight |
| Plum `#2B1B2E` | Text, dark bands, footer |
| Aqua `#1E9E8F` | Clean and done: prices, delivery, "free" |
| Sun `#E8A21C` | Warmth: same-day, offers, tips |
| Lilac `#7C65C0` | Trust: verification, terms, levels |
| Cream `#FFF8F3` | Page background |

Each accent has `Soft` (section background), `Mid` (badge background), the main colour (icons) and `Ink` (text on the tint, 4.5:1 or better). Screens use roles such as `colors.aquaSoft`, `colors.brandInk`, never hex values.

## Template (src/laundry/landing/template.tsx)
`NavBar`, `Band` (tone: base, white, blush, aqua, sun, lilac, plum, brand), `Head`, `FeatureCard`, `FactRow`, `Panel`, `Chip`, `IconBadge`, `Accordion`, `CtaBand`, `SiteFooter`.
New page = NavBar, a hero Band, 4 to 6 Bands, CtaBand, SiteFooter.

## Rules
- One tone per section; alternate light tones; plum or brand at most twice per page.
- Heading sizes come from `type` (hero, h1, lead). Spacing from `space`, corners from `radius`, depth from `elevation`.
- One primary button per section. Icons are Lucide names.
- Landing/pros copy is plain: no invented reviews, profiles or numbers.
