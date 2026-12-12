import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const servicesDir = path.resolve(__dirname, '..');

// Import TypeScript modules directly using Node 24 type-stripping
const deepLinkMod = await import(path.join(servicesDir, 'deepLink.ts'));
const { parseDeepLink, isDeepLink, DEEP_LINK_HOSTS, DEEP_LINK_SCHEMES } = deepLinkMod;
const nativeFilesMod = await import(path.join(servicesDir, 'nativeFiles.ts'));
const { validateFile } = nativeFilesMod;
const biometricMod = await import(path.join(servicesDir, 'biometric.ts'));
const { biometricService } = biometricMod;

test('deepLink: resolves product, seller, category, auth, and legacy URLs', () => {
    assert.equal(parseDeepLink('https://app.suqafuran.com/listing/123'), '/listing/123');
    assert.equal(parseDeepLink('https://suqafuran.com/product/456?ref=share'), '/listing/456?ref=share');
    assert.equal(parseDeepLink('https://www.suqafuran.com/ad/789'), '/listing/789');
    assert.equal(parseDeepLink('https://suqafuran.com/seller/nairobi-tech'), '/shop/nairobi-tech');
    assert.equal(parseDeepLink('https://suqafuran.com/sellers/kiza-store'), '/shop/kiza-store');
    assert.equal(parseDeepLink('https://suqafuran.com/category/electronics?sort=price'), '/electronics?sort=price');
    assert.equal(parseDeepLink('https://suqafuran.com/login'), '/login');
    assert.equal(parseDeepLink('https://suqafuran.com/signin'), '/login');
    assert.equal(parseDeepLink('https://suqafuran.com/register'), '/signup');
    assert.equal(parseDeepLink('https://suqafuran.com/reset-password?token=abc'), '/reset-password?token=abc');
    assert.equal(parseDeepLink('https://suqafuran.com/forgot-password'), '/reset-password');
    assert.equal(parseDeepLink('https://suqafuran.com/account/reset'), '/reset-password');
    assert.equal(parseDeepLink('https://suqafuran.com/app/listing/99'), '/listing/99');
});

test('deepLink: resolves custom URL schemes (com.suqafuran.app:// and suqafuran://)', () => {
    assert.equal(parseDeepLink('suqafuran://listing/42'), '/listing/42');
    assert.equal(parseDeepLink('com.suqafuran.app://shop/demo-shop'), '/shop/demo-shop');
    assert.equal(parseDeepLink('suqafuran://messages?userId=17'), '/messages?userId=17');
    assert.equal(isDeepLink('suqafuran://reset-password?token=xyz'), true);
});

test('deepLink: rejects untrusted external domains', () => {
    assert.equal(parseDeepLink('https://evil.example.com/listing/1'), null);
    assert.equal(isDeepLink('https://evil.example.com/login'), false);
    assert.ok(DEEP_LINK_HOSTS.includes('suqafuran.com'));
    assert.ok(DEEP_LINK_SCHEMES.includes('com.suqafuran.app'));
});

test('well-known files exist and are valid JSON with matching package/team IDs', () => {
    const rootDir = path.resolve(servicesDir, '../../..');
    const assetLinksPath = path.join(rootDir, 'shops-app/public/.well-known/assetlinks.json');
    const aasaPath = path.join(rootDir, 'shops-app/public/.well-known/apple-app-site-association');

    const assetLinks = JSON.parse(fs.readFileSync(assetLinksPath, 'utf8'));
    assert.equal(assetLinks[0].target.package_name, 'com.suqafuran.app');
    assert.ok(assetLinks[0].target.sha256_cert_fingerprints.length > 0);

    const aasa = JSON.parse(fs.readFileSync(aasaPath, 'utf8'));
    assert.equal(aasa.applinks.details[0].appID, '2969422VU2.com.suqafuran.app');
    const paths = aasa.applinks.details[0].components.map((c) => c['/']);
    assert.ok(paths.includes('/listing/*'));
    assert.ok(paths.includes('/reset-password*'));
});

test('native configs declare required Android permissions, iOS Info.plist keys, and URL schemes', () => {
    const rootDir = path.resolve(servicesDir, '../../..');
    const manifest = fs.readFileSync(
        path.join(rootDir, 'shops-app/android/app/src/main/AndroidManifest.xml'),
        'utf8',
    );
    for (const perm of [
        'POST_NOTIFICATIONS',
        'CAMERA',
        'READ_MEDIA_IMAGES',
        'ACCESS_FINE_LOCATION',
        'USE_BIOMETRIC',
    ]) {
        assert.ok(manifest.includes(perm), `Missing Android permission: ${perm}`);
    }
    assert.ok(manifest.includes('android:autoVerify="true"'));
    assert.ok(manifest.includes('android:scheme="suqafuran"'));

    for (const plistRel of ['shops-app/ios/App/App/Info.plist', 'ios/App/App/Info.plist']) {
        const plist = fs.readFileSync(path.join(rootDir, plistRel), 'utf8');
        for (const key of [
            'NSCameraUsageDescription',
            'NSPhotoLibraryUsageDescription',
            'NSLocationWhenInUseUsageDescription',
            'NSFaceIDUsageDescription',
            'remote-notification',
            'CFBundleURLTypes',
            '<string>suqafuran</string>',
        ]) {
            assert.ok(plist.includes(key), `Missing ${key} in ${plistRel}`);
        }
    }

    for (const appDelegateRel of ['shops-app/ios/App/App/AppDelegate.swift', 'ios/App/App/AppDelegate.swift']) {
        const swift = fs.readFileSync(path.join(rootDir, appDelegateRel), 'utf8');
        assert.ok(swift.includes('FirebaseApp.configure()'));
        assert.ok(swift.includes('canImport(FirebaseMessaging)'));
        assert.ok(swift.includes('capacitorDidRegisterForRemoteNotifications'));
    }
});

test('nativeFiles: validates allowed MIME types and max file size', () => {
    assert.equal(
        validateFile({ name: 'id.pdf', size: 1024 * 1024, mimeType: 'application/pdf' }, { maxSizeMB: 5 }),
        null,
    );
    assert.match(
        validateFile({ name: 'script.sh', size: 100, mimeType: 'application/x-sh' }, {
            maxSizeMB: 5,
            allowedTypes: ['application/pdf', 'image/jpeg'],
        }),
        /unsupported file type/,
    );
    assert.match(
        validateFile({ name: 'huge.pdf', size: 8 * 1024 * 1024, mimeType: 'application/pdf' }, { maxSizeMB: 5 }),
        /larger than 5MB/,
    );
});

test('biometricService: returns safe fallback on non-native web runtime', async () => {
    const avail = await biometricService.getAvailability();
    assert.equal(avail.available, false);
    assert.equal(await biometricService.isEnabled(), false);
    assert.equal(await biometricService.getStoredSession(), null);
    await assert.rejects(() => biometricService.verifyIdentity(), /only available on mobile devices/);
});
