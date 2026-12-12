# Suqafuran Native Mobile Capabilities Guide (Capacitor 8)

This document covers the architecture, configuration, permissions, testing, and release checklist for Suqafuran's native mobile capabilities across **Android**, **iOS**, and **Web** (`shops-app` Vite + React + Capacitor 8 + FastAPI backend).

---

## 1. Installed Capacitor Runtime & Plugins

Production mobile builds execute inside `shops-app/` (CI workflows `.github/workflows/android.yml` and `.github/workflows/ios.yml`), with iOS project configurations synchronized between `shops-app/ios/App/App` and `ios/App/App`.

| Capability | Plugin Package | Version |
|---|---|---|
| Core & Native Platforms | `@capacitor/core`, `@capacitor/android`, `@capacitor/ios` | `^8.4.2` |
| Push Notifications | `@capacitor/push-notifications` | `^8.1.2` |
| Camera & Image Capture | `@capacitor/camera` | `8.2.8` |
| Multi-image & Document Picker | `@capawesome/capacitor-file-picker` | `8.1.1` |
| Geolocation | `@capacitor/geolocation` | `8.2.6` |
| Biometric Auth | `@capgo/capacitor-native-biometric` | `8.9.3` |
| Encrypted Keystore / Keychain | `@aparajita/capacitor-secure-storage` | `8.0.1` |
| Filesystem & Downloads | `@capacitor/filesystem` | `8.1.6` |
| Native OS Share Sheet | `@capacitor/share` | `8.0.3` |
| App Links / Universal Links | `@capacitor/app` | `8.1.0` |

---

## 2. Capability Matrix (Android / iOS / Web)

### 2.1 Push Notifications (FCM / APNs)
- **Frontend Service**: `shops-app/src/services/push-notifications.ts`, initialized in `shops-app/src/App.tsx`, token synced in `shops-app/src/Providers.tsx`, cleared cleanly with bearer header on logout in `shops-app/src/store/useAuth.ts`.
- **Foreground UI**: `shops-app/src/components/shared/NotificationToast.tsx` listens for `PUSH_RECEIVED_EVENT` (`suqafuran:push-received`) and renders an interactive banner toast that navigates to messages, orders, listings, or account screens on tap.
- **Android**: Uses `shops-app/android/app/google-services.json`, `POST_NOTIFICATIONS` runtime permission (API 33+), and creates notification channel `suqafuran_alerts` matching `backend/app/utils/push.py`.
- **iOS**: Uses `shops-app/ios/App/App/GoogleService-Info.plist`, `UIBackgroundModes: ["remote-notification"]` in `Info.plist`, `aps-environment` in `App.entitlements`, and `PushNotifications.presentationOptions = ['badge', 'sound', 'alert']` in `shops-app/capacitor.config.ts`. `AppDelegate.swift` bridges APNs -> FCM token automatically when `FirebaseMessaging` is linked (`#if canImport(FirebaseMessaging)`).
- **Web**: Safely no-ops (`Capacitor.isNativePlatform()` guard) while keeping WebSocket / SSE realtime toasts active.
- **Backend**: `PUT /api/v1/users/me/device-token`, `DELETE /api/v1/users/me/device-token`, `POST|PUT|DELETE /api/v1/notifications/device-token`, `POST /api/v1/notifications/test-push`, `backend/app/utils/push.py`.

### 2.2 Camera & Image Uploads
- **Services & Hooks**: `shops-app/src/services/camera.ts`, `shops-app/src/services/imageService.ts`, `shops-app/src/hooks/useImagePicker.ts`.
- **UI Wiring**:
  - Product Listing Wizard: `shops-app/src/components/features/ImageUploader.tsx` (native Capture Photo + multi-select Choose Photos, validation, client compression via `browser-image-compression`, local blob preview thumbnails, upload progress bar `0–100%`).
  - Profile Avatar: `shops-app/src/pages/AccountPage.tsx` (native Camera + Gallery selection with compression).
  - Chat Attachments: `shops-app/src/pages/MessagesPage.tsx` (native Camera + Gallery buttons with preview & validation).
- **Preserved Backend Endpoints**: `/api/v1/listings/upload`, `/api/v1/listings/upload-multiple`, `/api/v1/listings/upload-video`, `/api/v1/users/me/avatar`.

### 2.3 GPS & Location
- **Service & Hook**: `shops-app/src/services/location.ts`, `shops-app/src/hooks/useGeolocation.ts`.
- **UI Wiring**: `shops-app/src/components/shared/LocationPickerModal.tsx` requests foreground permissions only when the user taps "Use my current location", supports reverse geocoding + nearest-shop haversine distance calculation (`getNearbyShops`, `getNearbyListings`), and falls back gracefully to IP/city selection when denied. Continuous background `watchPosition` tracking is intentionally disabled.
- **Native Permissions**: `ACCESS_COARSE_LOCATION` & `ACCESS_FINE_LOCATION` on Android; `NSLocationWhenInUseUsageDescription` on iOS.

### 2.4 Biometric Authentication
- **Service & Hook**: `shops-app/src/services/biometric.ts`, `shops-app/src/hooks/useBiometric.ts`.
- **Security Design**:
  - No raw biometric templates or passwords are ever stored.
  - After OS Face ID / Touch ID / Fingerprint prompt succeeds (`NativeBiometric.verifyIdentity`), the JWT session token is read from native hardware-backed storage (`@aparajita/capacitor-secure-storage` — iOS Keychain / Android EncryptedSharedPreferences), bounded by a 30-day client TTL, and cryptographically verified against FastAPI `/api/v1/auth/me` before activating the session.
  - Stale/401 tokens are automatically wiped from secure storage.
- **UI Wiring**:
  - Sign-in & enrollment opt-in: `shops-app/src/pages/LoginPage.tsx`.
  - Toggle on/off inside account settings: `shops-app/src/pages/AccountPage.tsx`.
- **Web**: Safely disabled (`Biometric sign-in is only available on mobile devices`).

### 2.5 Native File Access
- **Service**: `shops-app/src/services/nativeFiles.ts`.
- **Capabilities**: Image & PDF document picking via `@capawesome/capacitor-file-picker` (`readData: true`), MIME/size validation (`validateFile`), authenticated downloads via `@capacitor/filesystem`, and OS share sheet integration via `@capacitor/share`.
- **UI Wiring**:
  - Verification ID / PDF document upload: `shops-app/src/pages/SellerVerificationPage.tsx` (5MB PDF/image validation + native file picker).
  - Seller PDF Report downloads & sharing: `shops-app/src/pages/SellerReportsPage.tsx` (`saveBlobAndShare` saves natively and opens the share sheet).
  - Product listing link sharing: `shops-app/src/pages/ListingDetailPage.tsx`.

### 2.6 Deep Linking (App Links & Universal Links)
- **Parser & Hook**: `shops-app/src/services/deepLink.ts`, `shops-app/src/hooks/useDeepLinks.ts` (mounted in `shops-app/src/App.tsx`).
- **Supported Routes**: Product (`/listing/:id`, `/product/:id`, `/ad/:id`), Seller/Shop (`/shop/:slug`, `/seller/:slug`, `/sellers/:slug`), Category (`/category/:slug`, `/categories/:slug`, `/:slug`), Auth (`/login`, `/signin`, `/signup`, `/register`, `/reset-password`, `/forgot-password`, `/account/reset`), Messages (`/messages`), Orders (`/orders`).
- **Auth & Query Preservation**: `shops-app/src/pages/LoginPage.tsx` preserves `pathname + search + hash` across `ProtectedRoute` redirects so protected deep links return cleanly after password, OTP, or biometric sign-in.
- **Native Configuration**:
  - Android: `autoVerify="true"` HTTPS App Links + custom schemes (`com.suqafuran.app://`, `suqafuran://`) in `shops-app/android/app/src/main/AndroidManifest.xml`.
  - iOS: `applinks:` Associated Domains in `App.entitlements`, `CFBundleURLTypes` schemes in `Info.plist`.
  - Server verification files: Served with `application/json` by `backend/app/main.py` (`/.well-known/assetlinks.json`, `/.well-known/apple-app-site-association`), proxied directly by `nginx/suqafuran-backend.conf` & `nginx/suqafuran-frontend.conf`, and mirrored in `shops-app/public/.well-known/`.

---

## 3. Environment Variables & Firebase Setup

| Variable / File | Purpose | Where Configured |
|---|---|---|
| `FIREBASE_CREDENTIALS_PATH` | Path to Firebase Admin SDK service-account JSON for sending FCM pushes | Backend `.env` / `docker-compose.yml` (fallback globs `*firebase-adminsdk*.json`) |
| `shops-app/android/app/google-services.json` | Android Firebase config (`com.suqafuran.app`, project `campusmart-a4159`) | Android Gradle `com.google.gms.google-services` |
| `shops-app/ios/App/App/GoogleService-Info.plist` & `ios/App/App/GoogleService-Info.plist` | iOS Firebase config (`com.suqafuran.app`) | Xcode App target bundle resources |
| `FirebaseMessaging` SPM package | Converts iOS APNs device token to FCM registration token when linked | Xcode -> App target -> Package Dependencies (`https://github.com/firebase/firebase-ios-sdk`) |

> **Important Note for iOS Push Delivery**: `@capacitor/push-notifications` posts raw APNs hex tokens by default unless `FirebaseMessaging` is linked into the Xcode `App` target. `AppDelegate.swift` already includes `#if canImport(FirebaseMessaging)` to exchange APNs tokens for FCM tokens automatically once `FirebaseMessaging` is linked in Xcode.

---

## 4. Testing & Verification

### Automated Checks
```bash
# 1. Build frontend production bundle (used by Capacitor)
cd shops-app && npm run build

# 2. Run Node unit tests for deep links, native permissions, and well-known files
node --test src/services/__tests__/nativeCapabilities.test.mjs

# 3. Sync Capacitor native plugins & web assets
npx cap sync
```

### Real-Device Verification Matrix
1. **Push Notifications**: Sign in on Android + iOS -> confirm `PUT /api/v1/users/me/device-token` returns `200` -> call `POST /api/v1/notifications/test-push` while app is (a) foreground (verify toast + tap navigation), (b) background, (c) terminated -> log out and verify `fcm_token` is cleared so device stops receiving pushes.
2. **Camera & Image Uploads**: Open Post Ad -> tap **Take Photo** and **Choose Photos** -> confirm preview thumbnails, size validation (>10MB rejected), compression, upload progress (`0–100%`), and uploaded Cloudinary URLs. Test avatar update in Account and photo attach in Messages.
3. **GPS & Location**: Open Location modal -> deny permission once to verify city fallback -> grant permission to verify GPS reverse geocode + nearby shops distance sorting.
4. **Biometrics**: Log in on real iOS (Face ID / Touch ID) and Android (Fingerprint) -> toggle in Account Security -> sign out -> tap **Sign in with Face ID / Fingerprint** on Login -> verify biometric unlock logs in cleanly.
5. **Native Files**: Open Seller Verification on Android & iOS -> pick a PDF + JPEG <=5MB -> verify upload -> open Seller Reports -> download report and verify native OS Share Sheet appears.
6. **Deep Links**: Open `https://app.suqafuran.com/listing/<id>`, `https://app.suqafuran.com/orders?orderId=1` (logged out -> sign in -> verify redirect), and `suqafuran://reset-password?token=test` on both cold start and warm background states.

---

## 5. Production Deployment & Release Checklist

1. **Android Play App Signing SHA-256**: Verify whether Google Play App Signing re-signs uploads with an App Signing Key different from `suqafuran.jks`. If yes, add the Play Console App Signing SHA-256 fingerprint to `_ANDROID_SHA256` in `backend/app/main.py` and `shops-app/public/.well-known/assetlinks.json`.
2. **Nginx Reload**: Deploy updated `nginx/suqafuran-backend.conf` and `nginx/suqafuran-frontend.conf` (`nginx -t && nginx -s reload`) so `/.well-known/apple-app-site-association` returns `HTTP 200` with `Content-Type: application/json` and zero redirects.
3. **Verify External Endpoints**:
   - `curl -i https://app.suqafuran.com/.well-known/assetlinks.json`
   - `curl -i https://app.suqafuran.com/.well-known/apple-app-site-association`
4. **Sync & Build Release Binaries**:
   - Trigger GitHub Actions `.github/workflows/android.yml` (`versionName "2.1.1"`) and `.github/workflows/ios.yml` (`xcode-27`).
   - Before distributing iOS builds for FCM push, confirm Apple Push Notifications (APNs Key `.p8`) is uploaded in Firebase Console for Team ID `2969422VU2` / Bundle ID `com.suqafuran.app`, and `FirebaseMessaging` is added to the Xcode target if using FCM directly on iOS.
