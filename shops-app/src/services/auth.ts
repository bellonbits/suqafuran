import api, { API_BASE_URL } from './api';
import { isCapacitorApp } from '../lib/capacitor-utils';
import type { User } from '../types';

interface OtpAck {
    success: boolean;
    cooldown_seconds: number;
}

export const authService = {
    getGoogleLoginUrl(returnPath?: string): string {
        if (typeof window !== 'undefined' && returnPath) {
            try {
                localStorage.setItem('suqafuran_auth_return_to', returnPath);
            } catch {
                // Ignore storage errors
            }
        }
        const baseUrl = `${API_BASE_URL.replace(/\/$/, '')}/auth/login/google`;
        return isCapacitorApp() ? `${baseUrl}?app=1` : baseUrl;
    },

    startGoogleLogin(returnPath?: string): void {
        const url = this.getGoogleLoginUrl(returnPath);
        if (typeof window === 'undefined') return;
        if (isCapacitorApp()) {
            // Open in external browser (Safari/Chrome) so Google OAuth works and deep-links back into the app
            const opened = window.open(url, '_blank', 'noopener,noreferrer');
            if (!opened) {
                window.location.href = url;
            }
            return;
        }
        window.location.href = url;
    },

    async loginWithPassword(email: string, password: string, turnstile_token?: string): Promise<{ access_token: string }> {
        const { data } = await api.post('/login/access-token', {
            email,
            password,
            ...(turnstile_token ? { turnstile_token } : {}),
        });
        return data;
    },

    async getMe(token: string): Promise<User> {
        const { data } = await api.get<User>('/users/me', {
            headers: { Authorization: `Bearer ${token}` },
        });
        return data;
    },

    // --- Email OTP (signup and passwordless sign-in) ---
    async requestEmailOtp(email: string, turnstile_token?: string): Promise<OtpAck> {
        const { data } = await api.post('/auth/request-otp', {
            email,
            ...(turnstile_token ? { turnstile_token } : {}),
        });
        return data;
    },

    async signupEmail(payload: { full_name: string; email: string; password: string; phone?: string; promo_code?: string; turnstile_token?: string }): Promise<OtpAck> {
        const { data } = await api.post('/auth/signup', payload);
        return data;
    },

    async verifyEmailOtp(email: string, otp: string): Promise<{ access_token: string; token_type: string }> {
        const { data } = await api.post('/auth/verify-otp', { email, otp });
        return data;
    },

    // --- Phone OTP (SMS via Africa's Talking) ---
    async requestPhoneOtp(phone: string, turnstile_token?: string): Promise<OtpAck> {
        const { data } = await api.post('/auth/request-phone-otp', {
            phone,
            ...(turnstile_token ? { turnstile_token } : {}),
        });
        return data;
    },

    async signupPhone(payload: { full_name: string; phone: string; promo_code?: string; turnstile_token?: string }): Promise<OtpAck> {
        const { data } = await api.post('/auth/signup-phone', payload);
        return data;
    },

    async verifyPhoneOtp(phone: string, otp: string): Promise<{ access_token: string; token_type: string }> {
        const { data } = await api.post('/auth/verify-phone-otp', { phone, otp });
        return data;
    },

    // --- Password Reset ---
    async requestPasswordReset(email: string): Promise<OtpAck> {
        const { data } = await api.post('/users/forgot-password', { email });
        return { success: true, cooldown_seconds: 60 };
    },

    async verifyPasswordResetCode(email: string, code: string): Promise<{ success: boolean }> {
        // Just validate format on frontend, actual validation happens during reset
        if (code.length !== 6 || isNaN(Number(code))) {
            throw new Error('Code must be 6 digits');
        }
        return { success: true };
    },

    async resetPassword(email: string, code: string, new_password: string): Promise<{ success: boolean }> {
        const { data } = await api.post('/users/reset-password', {
            email,
            code,
            new_password,
        });
        return data;
    },
};
