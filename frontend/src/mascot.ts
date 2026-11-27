// Tez mascot illustrations (transparent PNGs, 512px). Full-size 1024px set: /api/mascot/
export const mascot = {
  welcome: require("../assets/images/tez/tez_01_welcome.png"),
  bookingConfirmed: require("../assets/images/tez/tez_02_booking_confirmed.png"),
  schedule: require("../assets/images/tez/tez_03_schedule.png"),
  serviceProgress: require("../assets/images/tez/tez_04_service_progress.png"),
  serviceCompleted: require("../assets/images/tez/tez_05_service_completed.png"),
  membership: require("../assets/images/tez/tez_06_membership.png"),
  addons: require("../assets/images/tez/tez_07_addons.png"),
  concierge: require("../assets/images/tez/tez_08_concierge.png"),
  onTheWay: require("../assets/images/tez/tez_09_on_the_way.png"),
  feedback: require("../assets/images/tez/tez_10_feedback.png"),
  referral: require("../assets/images/tez/tez_11_referral.png"),
  offers: require("../assets/images/tez/tez_12_offers.png"),
  tips: require("../assets/images/tez/tez_13_home_care_tips.png"),
  emptyState: require("../assets/images/tez/tez_14_empty_state.png"),
  milestone: require("../assets/images/tez/tez_15_milestone.png"),
};
export type MascotPose = keyof typeof mascot;
