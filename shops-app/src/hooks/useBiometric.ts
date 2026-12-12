import { useCallback, useEffect, useState } from 'react';
import { BiometryType } from '@capgo/capacitor-native-biometric';
import { biometricService, type BiometricAvailability, type BiometricSession } from '@/services/biometric';

export function useBiometric() {
    const [availability, setAvailability] = useState<BiometricAvailability>({
        available: false,
        biometryType: BiometryType.NONE,
        label: 'Biometrics',
    });
    const [enabled, setEnabled] = useState(false);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        let active = true;
        (async () => {
            const [avail, isEnabled] = await Promise.all([
                biometricService.getAvailability(),
                biometricService.isEnabled(),
            ]);
            if (!active) return;
            setAvailability(avail);
            setEnabled(isEnabled);
            setLoading(false);
        })();
        return () => {
            active = false;
        };
    }, []);

    const enable = useCallback(async (session: BiometricSession): Promise<boolean> => {
        try {
            const ok = await biometricService.enable(session);
            setEnabled(ok);
            if (!ok) setError('Biometric sign-in is not available on this device.');
            return ok;
        } catch (err: any) {
            setError(err?.message || 'Unable to enable biometric sign-in.');
            return false;
        }
    }, []);

    const disable = useCallback(async () => {
        await biometricService.disable();
        setEnabled(false);
    }, []);

    const unlock = useCallback(async (): Promise<BiometricSession> => {
        setError(null);
        try {
            return await biometricService.unlock();
        } catch (err: any) {
            setError(err?.message || 'Biometric authentication failed.');
            throw err;
        }
    }, []);

    return {
        availability,
        enabled,
        loading,
        error,
        enable,
        disable,
        unlock,
        clearError: () => setError(null),
    };
}

export default useBiometric;
