/** Native builds do not send web analytics. The web version is in analytics.web.ts. */
export const trackPage = (_path: string) => {};
export const track = (_event: string, _params?: Record<string, any>) => {};
