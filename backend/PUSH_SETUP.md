# Push notifications with Firebase (FCM)

Every in-app notification (`core.notify`) also goes out as a push to the person's phones, unless they turned push off in
their notification settings. If Firebase isn't configured the old relay is used, so nothing breaks while you set this up.

## 1. Firebase project
1. In the Firebase console create (or open) a project and add an **Android** app with package `com.emergent.tezhelpcare.u1pups`
   and an **iOS** app with bundle id `com.emergent.tezhelpcare.u1pups`.
2. Download `google-services.json` (Android) and `GoogleService-Info.plist` (iOS).
3. iOS only: Project settings > Cloud Messaging > upload your **APNs authentication key** (.p8) with its Key ID and Team ID.

## 2. Server
Project settings > Service accounts > **Generate new private key**. Put the JSON in one environment variable:

    FIREBASE_SERVICE_ACCOUNT_JSON='{"type":"service_account", ...}'     # raw JSON, or the same JSON base64-encoded

(or `FIREBASE_SERVICE_ACCOUNT_FILE=/path/key.json`). Optional: `FIREBASE_PROJECT_ID`, `IOS_BUNDLE_ID`,
`FIREBASE_APNS_SANDBOX=true` for development iOS builds. Restart the server.

## 3. Mobile app
Add the two files to the `frontend/` folder and reference them in `app.json`:

    "ios":     { "googleServicesFile": "./GoogleService-Info.plist", ... }
    "android": { "googleServicesFile": "./google-services.json", ... }

Then make a new build (`eas build`). Push does not work in Expo Go; it needs a development or production build.

## 4. Check it
Admin > Settings > **Push notifications** shows whether Firebase is connected and how many phones are registered.
Open the app on your phone, allow notifications, then press **Send a test to my phone**.

## How it behaves
- A phone is registered when someone signs in, and removed when they sign out. Up to 10 phones per person.
- Phones Firebase reports as gone are removed automatically.
- iOS gives an Apple token; the server exchanges it for a Firebase token with Firebase's import call.
- Notifications that repeat (same `dedupe` key) are not sent twice.
- Web (browser) push is not included.
