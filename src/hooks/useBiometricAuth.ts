import { useCallback, useEffect, useState } from 'react';
import biometricService from '../services/biometricService';
import type { BiometricAvailability } from '../services/biometricService';
import { authService } from '../services/authService';
import { useAuthStore } from '../store/useAuthStore';

export function useBiometricAuth() {
    const token = useAuthStore((s) => s.token);
    const user = useAuthStore((s) => s.user);
    const login = useAuthStore((s) => s.login);

    const [availability, setAvailability] = useState<BiometricAvailability | null>(null);
    const [enabled, setEnabled] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const refresh = useCallback(async () => {
        const availabilityResult = await biometricService.getAvailability();
        setAvailability(availabilityResult);
        setEnabled(await biometricService.isEnabled());
    }, []);

    useEffect(() => {
        refresh();
    }, [refresh]);

    const enable = useCallback(async (): Promise<boolean> => {
        setBusy(true);
        setError(null);
        try {
            if (!token) throw new Error('You must be signed in to enable biometrics.');
            const success = await biometricService.enable({ token, user, savedAt: Date.now() });
            if (!success) throw new Error('Biometric authentication is not available on this device.');
            setEnabled(true);
            return true;
        } catch (err: any) {
            setError(err?.message || 'Unable to enable biometric authentication.');
            return false;
        } finally {
            setBusy(false);
        }
    }, [token, user]);

    const disable = useCallback(async () => {
        setBusy(true);
        try {
            await biometricService.disable();
            setEnabled(false);
        } finally {
            setBusy(false);
        }
    }, []);

    const unlock = useCallback(async (): Promise<boolean> => {
        setBusy(true);
        setError(null);
        try {
            const session = await biometricService.unlock();
            useAuthStore.setState({ token: session.token });
            const me = await authService.getMe();
            login(me, session.token);
            return true;
        } catch (err: any) {
            useAuthStore.setState({ token: null, user: null, isAuthenticated: false });
            setError(err?.message || 'Biometric sign-in failed. Please use your password.');
            return false;
        } finally {
            setBusy(false);
        }
    }, [login]);

    return {
        availability,
        enabled,
        busy,
        error,
        enable,
        disable,
        unlock,
        refresh,
        supported: Boolean(availability?.available),
    };
}

export default useBiometricAuth;
