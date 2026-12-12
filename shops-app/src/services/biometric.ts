import { Capacitor } from '@capacitor/core';
import { NativeBiometric, BiometryType } from '@capgo/capacitor-native-biometric';
import { SecureStorage } from '@aparajita/capacitor-secure-storage';
import type { User } from '@/types';

export interface BiometricSession {
    token: string;
    user?: User | null;
    savedAt: number;
}

export interface BiometricAvailability {
    available: boolean;
    biometryType: BiometryType;
    label: string;
    reason?: string;
}

const SESSION_KEY = 'suqafuran.biometric.session';
const MAX_SESSION_AGE_MS = 30 * 24 * 60 * 60 * 1000;

const isNative = () => Capacitor.isNativePlatform();

function biometryLabel(type: BiometryType): string {
    switch (type) {
        case BiometryType.FACE_ID:
            return 'Face ID';
        case BiometryType.TOUCH_ID:
            return 'Touch ID';
        case BiometryType.FINGERPRINT:
            return 'Fingerprint';
        case BiometryType.FACE_AUTHENTICATION:
            return 'Face Unlock';
        case BiometryType.IRIS_AUTHENTICATION:
            return 'Iris';
        case BiometryType.MULTIPLE:
            return 'Biometrics';
        case BiometryType.DEVICE_CREDENTIAL:
            return 'Device Credential';
        default:
            return 'Biometrics';
    }
}

export const biometricService = {
    isNative,

    async getAvailability(): Promise<BiometricAvailability> {
        if (!isNative()) {
            return { available: false, biometryType: BiometryType.NONE, label: 'Biometrics', reason: 'Native only' };
        }
        try {
            const result = await NativeBiometric.isAvailable({ useFallback: false });
            return {
                available: result.isAvailable,
                biometryType: result.biometryType,
                label: biometryLabel(result.biometryType),
                reason: result.isAvailable ? undefined : result.errorCode !== undefined ? String(result.errorCode) : undefined,
            };
        } catch (error: any) {
            return {
                available: false,
                biometryType: BiometryType.NONE,
                label: 'Biometrics',
                reason: error?.message || 'Biometric check failed',
            };
        }
    },

    async isEnabled(): Promise<boolean> {
        if (!isNative()) return false;
        try {
            const value = await SecureStorage.get(SESSION_KEY);
            return Boolean(value);
        } catch {
            return false;
        }
    },

    async enable(session: BiometricSession): Promise<boolean> {
        if (!isNative()) return false;
        const availability = await this.getAvailability();
        if (!availability.available) return false;
        await SecureStorage.set(SESSION_KEY, session as unknown as Record<string, unknown>);
        return true;
    },

    async disable(): Promise<void> {
        if (!isNative()) return;
        try {
            await SecureStorage.remove(SESSION_KEY);
        } catch {
            // best effort
        }
    },

    async getStoredSession(): Promise<BiometricSession | null> {
        if (!isNative()) return null;
        try {
            const value = await SecureStorage.get(SESSION_KEY);
            if (!value || typeof value !== 'object') return null;
            return value as unknown as BiometricSession;
        } catch {
            return null;
        }
    },

    async verifyIdentity(reason = 'Sign in to Suqafuran'): Promise<void> {
        if (!isNative()) {
            throw new Error('Biometric authentication is only available on mobile devices.');
        }
        await NativeBiometric.verifyIdentity({
            reason,
            title: 'Suqafuran',
            subtitle: 'Verify your identity to continue',
            description: reason,
            negativeButtonText: 'Use password',
            useFallback: true,
            fallbackTitle: 'Use password',
            maxAttempts: 3,
        });
    },

    async unlock(): Promise<BiometricSession> {
        await this.verifyIdentity();
        const session = await this.getStoredSession();
        if (!session?.token) {
            throw new Error('No saved session found. Please sign in with your password.');
        }
        if (session.savedAt && Date.now() - session.savedAt > MAX_SESSION_AGE_MS) {
            await this.disable();
            throw new Error('Your saved biometric session has expired. Please sign in again.');
        }
        return session;
    },
};

export default biometricService;
