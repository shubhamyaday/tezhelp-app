/** Native builds do not send web analytics. The web version is in analytics.web.ts. */
export const trackPage = (_path: string) => {};
export const track = (_event: string, _params?: Record<string, any>) => {};
export const attribution = (): Record<string, string> => ({});
export type TrackEvent = "find_location" | "generate_lead" | "sign_up" | "begin_checkout" | "add_payment_info" | "purchase" | "pro_application";
