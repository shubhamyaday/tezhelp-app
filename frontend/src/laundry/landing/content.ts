/** Landing page content. Pros and testimonials marked `sample: true` are placeholders: replace them with real people, with their permission, and the "sample" captions disappear. */
export type ProCard = { name: string; society: string; since: string; quote: string; rating: string; sample?: boolean };
export const PROS: ProCard[] = [
  { name: "Sunita D.", society: "Gurugram", since: "2026", quote: "I fold every shirt the way I fold my own family's. When my customers are happy, I am happy.", rating: "5.0", sample: true },
  { name: "Arjun R.", society: "Gurugram", since: "2026", quote: "Delicates are my favourite. I check every pocket and every label, because I know whose clothes they are.", rating: "4.9", sample: true },
  { name: "Kavita S.", society: "Gurugram", since: "2026", quote: "I work while my children are at school, and I know every family I wash for by name.", rating: "5.0", sample: true },
];

export type Quote = { name: string; place: string; text: string; sample?: boolean };
export const QUOTES: Quote[] = [
  { name: "Asha V.", place: "Gurugram", text: "Sundays are mine again. The bag leaves in the morning and comes back folded, and I even got the photo of the scale.", sample: true },
  { name: "Rohit M.", place: "Gurugram", text: "Two working parents, one very full laundry basket. Booking takes a minute, and I knew exactly who was coming to the door.", sample: true },
  { name: "Neha K.", place: "Gurugram", text: "I was nervous about my silk kurtas. I wrote a care note and they came back perfect.", sample: true },
  { name: "Imran S.", place: "Gurugram", text: "Pay by the kilo is so simple. No surprises, and pickup is free.", sample: true },
  { name: "Priya T.", place: "Gurugram", text: "Express saved me before a trip. Picked up at nine, back before dinner.", sample: true },
  { name: "Anil & Seema", place: "Gurugram", text: "It feels good that the money goes to someone from our own area. We tip every time.", sample: true },
];

export type Faq = { group: string; q: string; a: string };
export const FAQS: Faq[] = [
  { group: "Care of your laundry", q: "How do you wash my clothes?", a: "Your Laundry Pro sorts your clothes, washes them with regular detergent, dries them and folds them. Choose Wash + Iron if you want them ironed too." },
  { group: "Care of your laundry", q: "Can I ask for special care?", a: "Yes. Add a care note when you book, such as 'cold wash only' or 'no bleach'. Your Laundry Pro sees it on their job screen." },
  { group: "Care of your laundry", q: "Do you keep my clothes separate from other people's?", a: "Your laundry is tagged and always kept together, separate from other orders." },
  { group: "Care of your laundry", q: "What can I not send?", a: "Leather, shoes, carpets and dry-clean-only clothes. We do not accept these." },
  { group: "Care of your laundry", q: "Can I use my own detergent?", a: "Include your detergent with your pickup. Your Laundry Pro will use it and return any leftover." },
  { group: "Pricing and payment", q: "How is the price worked out?", a: "By the weight of your clothes, taken by your Laundry Pro at your door when they collect it, rounded up to the next half kilo, with a minimum order of {min}. Pickup and delivery are free on every order." },
  { group: "Pricing and payment", q: "What do Wash + Fold and Wash + Iron cost?", a: "The current prices per kilo are shown on this page, for both next-day and Express. They are the same for everyone." },
  { group: "Pricing and payment", q: "Do you take clothes only for ironing?", a: "Yes, by the piece. Choose next-day, Express (same day) or Tez, which brings your clothes back within 120 minutes of pickup. The price per piece for each is shown on this page. Your Laundry Pro counts the clothes with you at your door. It is for everyday clothes like shirts, T-shirts, trousers and kurtas. We do not take sarees, suits, silk or heavy work yet." },
  { group: "Pricing and payment", q: "I do not know how much my laundry weighs. What do I enter?", a: "A rough guess is fine. A full bag is often around 5 to 8 kg. Your Laundry Pro weighs your clothes on a scale at your door when they pick them up, and you see the photo. You are charged for that real weight." },
  { group: "Pricing and payment", q: "When am I charged?", a: "You pay from your TezHelp wallet. When you book, the estimated amount is paid from the wallet. When your Laundry Pro weighs your clothes at pickup you are charged only for the real weight: if it is less, the difference goes back to your wallet, and if it is more, you pay the extra before delivery. GST and the Trust & Safety Fee are shown before you confirm." },
  { group: "Pricing and payment", q: "What if my laundry weighs much more than I guessed?", a: "You pay for the real weight. If it is much more than your estimate, we message you with the photo of the scale." },
  { group: "Pricing and payment", q: "Do you have offers?", a: "{offers} Invite a friend and you both get ₹100 credit after their first delivered order." },
  { group: "Pricing and payment", q: "Should I tip?", a: "Tips are never required. If you want to, you can tip ₹20, ₹50, ₹100 or any amount after delivery, and 100% goes to your Laundry Pro." },
  { group: "Pickup and delivery", q: "When will you pick up and bring my clothes back?", a: "Pick a pickup slot when you book. Next-day orders come back by 8 pm the next day. Express orders come back by 9 pm the same day. Tez, for ironing only, comes back within 120 minutes of pickup, and Tez pickups run from 10 am to 9 pm." },
  { group: "Pickup and delivery", q: "How late can I book?", a: "For a next-day pickup, book by 11:55 pm the night before, morning slots included. For Express the same day, book by 11 am." },
  { group: "Pickup and delivery", q: "Does pickup and delivery cost extra?", a: "Pickup and delivery are free on every order. Each service has a minimum order weight ({min}), shown as you book." },
  { group: "Pickup and delivery", q: "Do I need to be home?", a: "Someone should hand over the bag and receive it. Your Pro finds you using the exact map pin you set. At delivery your Pro takes a photo at the door, or asks for the 4-digit code the app shows you." },
  { group: "Pickup and delivery", q: "Can I change or cancel my order?", a: "You can cancel free of charge until your clothes are picked up, or move your pickup to a later time instead. After pickup, call support. If a cancellation fee ever applies, the app shows it before you confirm." },
  { group: "Pickup and delivery", q: "My pincode is not served yet. What now?", a: "Add yourself to the waitlist. We open new areas where people ask for us, and we will message you when a Laundry Pro starts in your pincode." },
  { group: "If something goes wrong", q: "What if my clothes are late?", a: "Late next-day orders get ₹50 credit. For late Express and Tez orders we refund the extra you paid over the next-day price." },
  { group: "If something goes wrong", q: "What if something is damaged, missing or not clean?", a: "Report it in the app within 48 hours of delivery. We wash again for free, or pay for damage up to ₹2,000 per order." },
  { group: "If something goes wrong", q: "How do I reach you?", a: "Call or message TezHelp support from the Help section in the app. Your calls with your Pro go through a TezHelp number, so your own number stays private." },
  { group: "Laundry Pros", q: "Who are the Laundry Pros?", a: "Trusted people from your own area who wash and iron clothes for customers nearby. Each one is ID-verified and approved by TezHelp, and you see their name, level and rating on every order." },
  { group: "Laundry Pros", q: "How do I become a Laundry Pro?", a: "Tap Become a Laundry Pro. Add your pincode and full address, pin your home on the map, and upload your Aadhaar (front and back) and PAN card (front), from your camera or gallery. After TezHelp verifies you, go online and start accepting jobs from your own pincode." },
  { group: "Laundry Pros", q: "How and when are Pros paid?", a: "Pros see exactly what they will earn before they accept a job. Money goes to their UPI every day at 9 pm, and they can withdraw earlier once they have ₹200." },
  { group: "Account", q: "How do I log in?", a: "With your mobile number and a 4-digit PIN. There are no passwords or codes to wait for." },
  { group: "Account", q: "Can businesses use TezHelp?", a: "TezHelp is for homes right now. Plans for businesses are not available yet." },
];
