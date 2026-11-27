import React, { useCallback, useRef, useState } from "react";

import { api } from "@/src/api";
import RazorpayCheckout, { CheckoutOrder, CheckoutResult } from "@/src/components/RazorpayCheckout";

type Outcome = { status: "paid"; result: any } | { status: "dismissed" } | { status: "failed"; reason: string };

// Opens checkout for a server-created order and verifies the payment server-side.
export function usePayment() {
  const [order, setOrder] = useState<CheckoutOrder | null>(null);
  const resolver = useRef<((o: Outcome) => void) | null>(null);

  const pay = useCallback((o: CheckoutOrder) => new Promise<Outcome>((resolve) => {
    resolver.current = resolve;
    setOrder(o);
  }), []);

  const onResult = async (r: CheckoutResult) => {
    const current = order;
    const resolve = resolver.current;
    if (r.type === "failed") {
      if (current?.order_id) api("/payments/failed", { body: { razorpay_order_id: current.order_id, reason: r.reason } }).catch(() => {});
      setOrder(null);
      resolver.current = null;
      return resolve?.({ status: "failed", reason: r.reason });
    }
    setOrder(null);
    resolver.current = null;
    if (r.type === "dismiss") return resolve?.({ status: "dismissed" });
    try {
      const result = current?.subscription_id
        ? await api("/memberships/autopay/verify", { body: { razorpay_payment_id: r.razorpay_payment_id, razorpay_subscription_id: current.subscription_id, razorpay_signature: r.razorpay_signature } })
        : await api("/payments/verify", { body: { razorpay_payment_id: r.razorpay_payment_id, razorpay_order_id: r.razorpay_order_id, razorpay_signature: r.razorpay_signature } });
      resolve?.({ status: "paid", result });
    } catch (e: any) {
      resolve?.({ status: "failed", reason: e.message });
    }
  };

  const element = <RazorpayCheckout order={order} onResult={onResult} />;
  return { pay, element };
}
