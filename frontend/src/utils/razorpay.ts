import { Platform } from "react-native";

/** What POST /laundry/wallet/topup gives back. */
export type TopupOrder = { mode: "razorpay" | "mock"; key_id: string; razorpay_order_id: string; amount: number; name: string; contact: string };
export type PaidProof = { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string };

let loading: Promise<void> | null = null;
function loadScript(): Promise<void> {
  if (typeof window !== "undefined" && (window as any).Razorpay) return Promise.resolve();
  if (!loading) {
    loading = new Promise<void>((ok, bad) => {
      const s = document.createElement("script");
      s.src = "https://checkout.razorpay.com/v1/checkout.js";
      s.onload = () => ok();
      s.onerror = () => { loading = null; bad(new Error("We could not load the payment window. Check your connection and try again.")); };
      document.body.appendChild(s);
    });
  }
  return loading;
}

/** Opens Razorpay's payment window and resolves with the proof of payment. Rejects with message "CANCELLED" if the person closes it. */
export async function openCheckout(o: TopupOrder): Promise<PaidProof> {
  if (o.mode === "mock") return { razorpay_order_id: o.razorpay_order_id, razorpay_payment_id: `pay_mock_${Date.now()}`, razorpay_signature: "mock" };
  if (Platform.OS !== "web") throw new Error("Adding money works on the TezHelp website for now: app.tezhelp.com");
  await loadScript();
  return new Promise<PaidProof>((ok, bad) => {
    const R = (window as any).Razorpay;
    const rz = new R({
      key: o.key_id,
      order_id: o.razorpay_order_id,
      amount: o.amount,
      currency: "INR",
      name: "TezHelp",
      description: "Add money to your TezHelp wallet",
      prefill: { name: o.name, contact: o.contact },
      theme: { color: "#C2335C" },
      handler: (r: PaidProof) => ok(r),
      modal: { ondismiss: () => bad(new Error("CANCELLED")) },
    });
    rz.on("payment.failed", (r: any) => bad(new Error(r?.error?.description || "The payment did not go through")));
    rz.open();
  });
}
