// One Tez. The old rule-based concierge screen is merged into the AI chat (app/te.tsx), which keeps its WhatsApp hand-off to a person.
import React from "react";

import { FeatureGuard } from "@/src/features";
import Te from "./te";

export default function Tez() {
  return <FeatureGuard feature="tez_ai"><Te /></FeatureGuard>;
}
