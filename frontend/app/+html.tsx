// @ts-nocheck
import { ScrollViewStyleReset } from "expo-router/html";
import type { PropsWithChildren } from "react";

export default function Root({ children }: PropsWithChildren) {
  return (
    <html lang="en" style={{ height: "100%" }}>
      <head>
        <meta charSet="utf-8" />
        <meta httpEquiv="X-UA-Compatible" content="IE=edge" />
        <meta
          name="viewport"
          content="width=device-width, initial-scale=1, shrink-to-fit=no"
        />
        {/*
          Disable body scrolling on web to make ScrollView components work correctly.
          If you want to enable scrolling, remove `ScrollViewStyleReset` and
          set `overflow: auto` on the body style below.
        */}
        <link rel="icon" href="/brand/favicon.svg" type="image/svg+xml" />
        <link rel="icon" href="/brand/favicon.ico" sizes="any" />
        <link rel="apple-touch-icon" href="/brand/tezhelp-app-icon-apple-touch-180.png" />
        <meta name="theme-color" content="#C2335C" />
        <meta name="facebook-domain-verification" content="08hgiagttnntrvcuqz28tyt3lnfbmy" />
        <link rel="manifest" href="/manifest.webmanifest" />
        <meta name="description" content="The smart way to do laundry. Book a verified Laundry Pro near you in Gurugram. Free pickup and delivery on orders of Rs 345 or more, wash and fold from Rs 69 a kg, back by 8 pm next day or same day with Express." />
        <meta property="og:site_name" content="TezHelp" />
        <meta property="og:type" content="website" />
        <meta property="og:title" content="TezHelp | The smart way to do laundry in Gurugram" />
        <meta property="og:description" content="Book a verified Laundry Pro near you. They collect, wash, fold or iron, and bring it back. Free pickup and delivery on orders of Rs 345 or more, pay by the kilo." />
        <meta property="og:image" content="/brand/tezhelp-logo-stacked.png" />
        <ScrollViewStyleReset />
        <style
          dangerouslySetInnerHTML={{
            __html: `
              body > div:first-child { position: fixed !important; top: 0; left: 0; right: 0; bottom: 0; }
              [role="tablist"] [role="tab"] * { overflow: visible !important; }
              [role="heading"], [role="heading"] * { overflow: visible !important; }
            `,
          }}
        />
      </head>
      <body
        style={{
          margin: 0,
          height: "100%",
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
        }}
      >
        {children}
      </body>
    </html>
  );
}
