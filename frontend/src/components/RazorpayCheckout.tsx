import React, { useEffect, useRef } from "react";
import { Modal, Platform, View } from "react-native";
import { WebView, WebViewMessageEvent } from "react-native-webview";

import { useTheme } from "@/src/theme";
import { Loading } from "@/src/ui";

export type CheckoutOrder = { key_id: string; order_id?: string; subscription_id?: string; amount: number; currency: string; description: string; prefill?: any };
export type CheckoutResult =
  | { type: "success"; razorpay_payment_id: string; razorpay_order_id?: string; razorpay_subscription_id?: string; razorpay_signature: string }
  | { type: "dismiss" }
  | { type: "failed"; reason: string };

const BRAND = "#034C33"; // Razorpay modal accent must stay brand green

function options(o: CheckoutOrder) {
  const base = { key: o.key_id, name: "TezHelp", description: o.description, prefill: o.prefill, theme: { color: BRAND } };
  // Autopay: the Razorpay subscription fixes the amount, so only subscription_id is passed.
  return o.subscription_id ? { ...base, subscription_id: o.subscription_id, recurring: 1 } : { ...base, amount: o.amount, currency: o.currency, order_id: o.order_id };
}

function html(o: CheckoutOrder) {
  return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="background:#FDFCF8">
<script src="https://checkout.razorpay.com/v1/checkout.js"></script>
<script>
const post = (m) => window.ReactNativeWebView.postMessage(JSON.stringify(m));
const opts = ${JSON.stringify(options(o))};
opts.handler = function (r) { post({ type: "success", ...r }); };
opts.modal = { ondismiss: function () { post({ type: "dismiss" }); } };
window.onload = function () {
  const rzp = new Razorpay(opts);
  rzp.on("payment.failed", function (r) { post({ type: "failed", reason: (r.error && r.error.description) || "Payment failed" }); });
  rzp.open();
};
</script></body></html>`;
}

async function loadWebScript() {
  if ((window as any).Razorpay) return;
  await new Promise<void>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("Checkout failed to load"));
    document.head.appendChild(s);
  });
}

// Opens Razorpay Standard Checkout (WebView on phones, Checkout.js on web). The result is
// always verified on the server; this component only relays Razorpay's callback.
export default function RazorpayCheckout({ order, onResult }: { order: CheckoutOrder | null; onResult: (r: CheckoutResult) => void }) {
  const { colors } = useTheme();
  const done = useRef(false);
  const lastFail = useRef("");
  // A failed attempt keeps the sheet open for retry; closing it afterwards reports the last failure.
  const settleDismiss = () => onResult(lastFail.current ? { type: "failed", reason: lastFail.current } : { type: "dismiss" });

  useEffect(() => {
    done.current = false;
    lastFail.current = "";
    if (!order || Platform.OS !== "web") return;
    (async () => {
      try {
        await loadWebScript();
        const rzp = new (window as any).Razorpay({
          ...options(order),
          handler: (r: any) => onResult({ type: "success", ...r }),
          modal: { ondismiss: () => !done.current && settleDismiss() },
        });
        rzp.on("payment.failed", (r: any) => { lastFail.current = r?.error?.description || "Payment failed"; });
        rzp.open();
      } catch (e: any) {
        onResult({ type: "failed", reason: e.message });
      }
    })();
  }, [order]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!order || Platform.OS === "web") return null;

  const onMessage = (e: WebViewMessageEvent) => {
    if (done.current) return;
    const m = JSON.parse(e.nativeEvent.data);
    if (m.type === "failed") { lastFail.current = m.reason; return; }
    done.current = true;
    if (m.type === "dismiss") return settleDismiss();
    onResult(m);
  };

  return (
    <Modal visible animationType="slide" onRequestClose={settleDismiss}>
      <View style={{ flex: 1, backgroundColor: colors.surface }} testID="razorpay-checkout">
        <WebView
          originWhitelist={["*"]}
          source={{ html: html(order), baseUrl: "https://checkout.razorpay.com" }}
          onMessage={onMessage}
          javaScriptEnabled
          startInLoadingState
          renderLoading={() => <Loading label="Opening secure payment…" />}
          style={{ flex: 1 }}
        />
      </View>
    </Modal>
  );
}
