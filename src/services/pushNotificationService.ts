import { Capacitor } from '@capacitor/core';
import { PushNotifications } from '@capacitor/push-notifications';
import type { PluginListenerHandle } from '@capacitor/core';
import type { PushNotificationSchema, ActionPerformed } from '@capacitor/push-notifications';
import api from './api';
import { parseDeepLink } from './deepLinkService';

type NavigateFn = (path: string) => void;

export type PushCategory =
    | 'order'
    | 'message'
    | 'account'
    | 'marketplace'
    | 'promotion'
    | 'system'
    | string;

export interface PushPayload {
    title?: string;
    body?: string;
    category: PushCategory;
    path: string | null;
    raw: Record<string, unknown>;
}

const listeners: PluginListenerHandle[] = [];
let _initialized = false;
let _navigate: NavigateFn | null = null;

function extractPath(data: Record<string, unknown>): string | null {
    const candidate =
        (data.path as string) ||
        (data.deeplink as string) ||
        (data.deep_link as string) ||
        (data.url as string) ||
        (data.link as string) ||
        null;
    if (!candidate) return null;
    return parseDeepLink(candidate) ?? (candidate.startsWith('/') ? candidate : null);
}

function normalize(data: Record<string, unknown>): PushPayload {
    const title = data.title ? String(data.title) : undefined;
    const body = data.body ? String(data.body) : (data.message ? String(data.message) : undefined);
    const category = (data.type || data.category || 'system') as PushCategory;
    return { title, body, category, path: extractPath(data), raw: data };
}

function emit(payload: PushPayload, state: 'foreground' | 'background' | 'terminated') {
    try {
        window.dispatchEvent(
            new CustomEvent('suqafuran:push', { detail: { ...payload, state } }),
        );
    } catch {
        // window may not exist in some native edge cases
    }
}

async function persistToken(token: string) {
    try {
        await api.put('/users/me/device-token', { device_token: token });
    } catch (error) {
        console.warn('[Push] Failed to save token to backend', error);
    }
}

export const pushNotificationService = {
    isSupported(): boolean {
        return Capacitor.isNativePlatform();
    },

    async setup(navigate: NavigateFn): Promise<void> {
        if (!Capacitor.isNativePlatform()) return;
        _navigate = navigate;
        if (_initialized) return;
        _initialized = true;

        try {
            let permission = await PushNotifications.checkPermissions();
            if (permission.receive === 'prompt' || permission.receive === 'prompt-with-rationale') {
                permission = await PushNotifications.requestPermissions();
            }
            if (permission.receive !== 'granted') {
                console.warn('[Push] Permission not granted');
                _initialized = false;
                return;
            }

            listeners.push(
                await PushNotifications.addListener('registration', async ({ value: token }) => {
                    console.log('[Push] FCM/APNs token received');
                    await persistToken(token);
                }),
            );

            listeners.push(
                await PushNotifications.addListener('registrationError', (error) => {
                    console.error('[Push] Registration error:', error);
                }),
            );

            listeners.push(
                await PushNotifications.addListener('pushNotificationReceived', (notification: PushNotificationSchema) => {
                    emit(normalize(notification.data || {}), 'foreground');
                }),
            );

            listeners.push(
                await PushNotifications.addListener('pushNotificationActionPerformed', (action: ActionPerformed) => {
                    const payload = normalize(action.notification.data || {});
                    emit(payload, 'background');
                    if (payload.path && _navigate) {
                        setTimeout(() => _navigate?.(payload.path as string), 350);
                    }
                }),
            );

            await PushNotifications.register();
        } catch (error) {
            console.error('[Push] Setup failed:', error);
            _initialized = false;
        }
    },

    async checkPermission(): Promise<string> {
        if (!Capacitor.isNativePlatform()) return 'unavailable';
        const permission = await PushNotifications.checkPermissions();
        return permission.receive;
    },

    async requestPermission(): Promise<string> {
        if (!Capacitor.isNativePlatform()) return 'unavailable';
        const permission = await PushNotifications.requestPermissions();
        return permission.receive;
    },

    async clearToken(): Promise<void> {
        if (!Capacitor.isNativePlatform()) return;
        try {
            await api.delete('/users/me/device-token');
        } catch {
            // best effort
        }
        await this.teardown();
    },

    async teardown(): Promise<void> {
        for (const listener of listeners.splice(0)) {
            try {
                await listener.remove();
            } catch {
                // ignore
            }
        }
        _initialized = false;
    },
};

export default pushNotificationService;
