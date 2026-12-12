"use client";

import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { ArrowLeft, Mail, Lock, Phone, Eye, EyeOff, Loader2, RotateCw, Fingerprint } from 'lucide-react';
import { Capacitor } from '@capacitor/core';
import { useAuthStore } from '@/store/useAuth';
import { authService } from '@/services/auth';
import { biometricService } from '@/services/biometric';
import { identifyUser, trackEvent, trackLogin } from '@/lib/analytics';
import { formatE164Phone, extractApiError } from '@/lib/phone';

const COUNTRY_CODES = [
    { code: '+254', label: 'Kenya +254', flag: '🇰🇪' },
    { code: '+252', label: 'Somalia +252', flag: '🇸🇴' },
    { code: '+251', label: 'Ethiopia +251', flag: '🇪🇹' },
    { code: '+253', label: 'Djibouti +253', flag: '🇩🇯' },
];

export default function LoginPage() {
    const navigate = useNavigate();
    const location = useLocation();
    const { user, login: storeLogin } = useAuthStore();

    const fromState = (location.state as any)?.from;
    const from = fromState
        ? `${fromState.pathname || '/shops'}${fromState.search || ''}${fromState.hash || ''}`
        : '/shops';

    const [method, setMethod] = useState<'email' | 'phone'>('email');
    const [step, setStep] = useState<'form' | 'otp'>('form');

    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [showPassword, setShowPassword] = useState(false);
    const [countryCode, setCountryCode] = useState('+254');
    const [localPhone, setLocalPhone] = useState('');
    const [otp, setOtp] = useState('');

    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [cooldown, setCooldown] = useState(0);

    const [biometricAvailable, setBiometricAvailable] = useState(false);
    const [biometricEnabled, setBiometricEnabled] = useState(false);
    const [biometricLabel, setBiometricLabel] = useState('Biometrics');
    const [biometricLoading, setBiometricLoading] = useState(false);
    const [biometricOptIn, setBiometricOptIn] = useState(true);

    const phone = formatE164Phone(countryCode, localPhone);

    useEffect(() => {
        if (!Capacitor.isNativePlatform()) return;
        let active = true;
        (async () => {
            const [availability, enabled] = await Promise.all([
                biometricService.getAvailability(),
                biometricService.isEnabled(),
            ]);
            if (!active) return;
            setBiometricAvailable(availability.available);
            setBiometricLabel(availability.label);
            setBiometricEnabled(availability.available && enabled);
        })();
        return () => {
            active = false;
        };
    }, []);

    useEffect(() => {
        if (user) {
            navigate(from, { replace: true });
        }
    }, [user, navigate, from]);

    useEffect(() => {
        if (cooldown <= 0) return;
        const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
        return () => clearTimeout(t);
    }, [cooldown]);

    const finishLogin = async (token: string) => {
        const me = await authService.getMe(token);
        storeLogin(me, token);
        identifyUser(me);
        trackEvent('Login', { method });
        trackLogin({ method, user_role: (me as any).role });

        if (Capacitor.isNativePlatform() && biometricAvailable && biometricOptIn) {
            try {
                await biometricService.enable({ token, user: me, savedAt: Date.now() });
                setBiometricEnabled(true);
            } catch {
                // Biometric enrollment is best-effort; never block sign-in.
            }
        }

        navigate(from, { replace: true });
    };

    const handleBiometricLogin = async () => {
        setError('');
        setBiometricLoading(true);
        try {
            const session = await biometricService.unlock();
            const me = await authService.getMe(session.token);
            storeLogin(me, session.token);
            identifyUser(me);
            trackEvent('Login', { method: 'biometric' });
            trackLogin({ method: 'biometric', user_role: (me as any).role });
            navigate(from, { replace: true });
        } catch (err: any) {
            const status = err?.response?.status;
            if (status === 401 || status === 403) {
                await biometricService.disable();
                setBiometricEnabled(false);
                setError('Your saved session expired. Please sign in with your password.');
            } else {
                setError(err?.message || 'Biometric sign-in failed. Please use your password.');
            }
        } finally {
            setBiometricLoading(false);
        }
    };

    const handleDisableBiometric = async () => {
        await biometricService.disable();
        setBiometricEnabled(false);
        setBiometricOptIn(false);
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');
        setLoading(true);

        try {
            if (method === 'email') {
                const { access_token } = await authService.loginWithPassword(email.trim().toLowerCase(), password);
                await finishLogin(access_token);
            } else {
                if (step === 'form') {
                    const ack = await authService.requestPhoneOtp(phone);
                    setCooldown(ack.cooldown_seconds || 60);
                    setStep('otp');
                } else {
                    const { access_token } = await authService.verifyPhoneOtp(phone, otp.trim());
                    await finishLogin(access_token);
                }
            }
        } catch (err: any) {
            setError(extractApiError(err, 'Invalid credentials. Please check and try again.'));
        } finally {
            setLoading(false);
        }
    };

    const handleResend = async () => {
        if (cooldown > 0) return;
        setError('');
        try {
            const ack = await authService.requestPhoneOtp(phone);
            setCooldown(ack.cooldown_seconds || 60);
        } catch (err: any) {
            setError(extractApiError(err, 'Failed to resend code'));
        }
    };

    return (
        <div className="min-h-[calc(100dvh-4rem)] sm:min-h-[calc(100vh-8rem)] flex flex-col justify-start sm:justify-center sm:items-center px-4 sm:px-6 py-6 sm:py-12 bg-white dark:bg-black">
            <div className="w-full max-w-md mx-auto">
                {/* Back Button */}
                <div className="mb-6">
                    <button
                        onClick={() => navigate(-1)}
                        className="w-10 h-10 rounded-full bg-slate-100 dark:bg-neutral-900 border border-slate-200/80 dark:border-neutral-800 flex items-center justify-center text-gray-700 dark:text-neutral-200 hover:bg-slate-200 dark:hover:bg-neutral-800 transition-colors shadow-sm"
                        aria-label="Go back"
                    >
                        <ArrowLeft className="w-5 h-5" />
                    </button>
                </div>

                {/* Header Title */}
                <div className="mb-8">
                    <h1 className="text-2xl sm:text-3xl font-black text-gray-900 dark:text-white tracking-tight">
                        Welcome Back
                    </h1>
                    <p className="text-xs sm:text-sm text-gray-500 dark:text-neutral-400 mt-1.5 font-medium">
                        Sign in to continue to Suqafuran marketplace
                    </p>
                </div>

                {/* Biometric quick sign-in */}
                {step === 'form' && biometricEnabled && (
                    <div className="mb-6">
                        <button
                            type="button"
                            onClick={handleBiometricLogin}
                            disabled={biometricLoading}
                            className="w-full py-3.5 rounded-2xl border border-slate-200 dark:border-neutral-800 bg-slate-50 dark:bg-neutral-900 hover:bg-slate-100 dark:hover:bg-neutral-800 font-bold text-sm text-gray-900 dark:text-white flex items-center justify-center gap-2 transition-all disabled:opacity-50"
                        >
                            {biometricLoading ? (
                                <Loader2 className="w-5 h-5 animate-spin" />
                            ) : (
                                <Fingerprint className="w-5 h-5 text-orange-600 dark:text-orange-400" />
                            )}
                            Sign in with {biometricLabel}
                        </button>
                        <button
                            type="button"
                            onClick={handleDisableBiometric}
                            className="mt-2 w-full text-[11px] font-semibold text-gray-500 dark:text-neutral-400 hover:underline"
                        >
                            Turn off biometric sign-in
                        </button>
                    </div>
                )}

                {/* Method Switcher */}
                {step === 'form' && (
                    <div className="flex p-1 mb-6 rounded-2xl bg-slate-100 dark:bg-neutral-900 border border-slate-200/70 dark:border-neutral-800">
                        <button
                            type="button"
                            onClick={() => { setMethod('email'); setError(''); }}
                            className={`flex-1 py-2 rounded-xl text-xs font-bold transition-all ${
                                method === 'email'
                                    ? 'bg-white dark:bg-neutral-800 text-gray-900 dark:text-white shadow-sm'
                                    : 'text-gray-500 dark:text-neutral-400 hover:text-gray-800'
                            }`}
                        >
                            Email
                        </button>
                        <button
                            type="button"
                            onClick={() => { setMethod('phone'); setError(''); }}
                            className={`flex-1 py-2 rounded-xl text-xs font-bold transition-all ${
                                method === 'phone'
                                    ? 'bg-white dark:bg-neutral-800 text-gray-900 dark:text-white shadow-sm'
                                    : 'text-gray-500 dark:text-neutral-400 hover:text-gray-800'
                            }`}
                        >
                            Phone Number
                        </button>
                    </div>
                )}

                {/* Error Banner */}
                {error && (
                    <div className="mb-5 p-3.5 rounded-2xl bg-red-50 dark:bg-red-950/30 border border-red-200/80 dark:border-red-900/50 text-red-600 dark:text-red-400 text-xs font-bold">
                        {error}
                    </div>
                )}

                {/* Form */}
                <form onSubmit={handleSubmit} className="space-y-4">                    {step === 'otp' ? (
                        <div className="space-y-4">
                            <div>
                                <label className="text-xs font-bold text-gray-700 dark:text-neutral-300 block mb-1">
                                    Verification Code
                                </label>
                                <p className="text-xs text-gray-500 dark:text-neutral-400 mb-2">
                                    We sent a 6-digit code to <span className="font-bold text-gray-800 dark:text-neutral-200">{phone}</span>
                                </p>
                                <input
                                    type="text"
                                    required
                                    autoFocus
                                    inputMode="numeric"
                                    placeholder="6-digit code"
                                    value={otp}
                                    onChange={(e) => setOtp(e.target.value)}
                                    maxLength={6}
                                    className="w-full rounded-2xl border border-slate-200 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/80 px-4 py-3.5 text-lg font-black tracking-[0.25em] text-center outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:focus:bg-neutral-950 text-gray-900 dark:text-white transition-all"
                                />
                            </div>

                            <div className="flex items-center justify-between text-xs pt-1">
                                <span className="text-gray-500 dark:text-neutral-400">Didn't receive code?</span>
                                <button
                                    type="button"
                                    onClick={handleResend}
                                    disabled={cooldown > 0}
                                    className="font-bold text-orange-600 dark:text-orange-400 hover:underline disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-1"
                                >
                                    {cooldown > 0 ? `Resend in ${cooldown}s` : <><RotateCw className="w-3 h-3" /> Resend</>}
                                </button>
                            </div>
                        </div>
                    ) : (
                        <>
                            {method === 'email' ? (
                                <div className="space-y-1.5">
                                    <label className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                        Email
                                    </label>
                                    <div className="relative">
                                        <Mail className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                        <input
                                            type="email"
                                            required
                                            placeholder="Enter your email"
                                            value={email}
                                            onChange={(e) => setEmail(e.target.value)}
                                            className="w-full rounded-2xl border border-slate-200 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/80 pl-11 pr-4 py-3.5 text-xs sm:text-sm font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:focus:bg-neutral-950 text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                        />
                                    </div>
                                </div>
                            ) : (
                                <div className="space-y-1.5">
                                    <label className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                        Phone Number
                                    </label>
                                    <div className="flex gap-2">
                                        <select
                                            value={countryCode}
                                            onChange={(e) => setCountryCode(e.target.value)}
                                            className="rounded-2xl border border-slate-200 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/80 px-2.5 py-3 text-xs font-bold outline-none focus:ring-2 focus:ring-orange-500 text-gray-800 dark:text-neutral-100"
                                        >
                                            {COUNTRY_CODES.map((c) => (
                                                <option key={c.code} value={c.code}>{c.label}</option>
                                            ))}
                                        </select>
                                        <div className="relative flex-1">
                                            <Phone className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                            <input
                                                type="tel"
                                                required
                                                placeholder="712345678"
                                                value={localPhone}
                                                onChange={(e) => setLocalPhone(e.target.value)}
                                                className="w-full rounded-2xl border border-slate-200 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/80 pl-11 pr-4 py-3.5 text-xs sm:text-sm font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:focus:bg-neutral-950 text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                            />
                                        </div>
                                    </div>
                                </div>
                            )}

                            {method === 'email' && (
                                <div className="space-y-1.5">
                                    <div className="flex items-center justify-between">
                                        <label className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                            Password
                                        </label>
                                        <Link
                                            to="/reset-password"
                                            className="text-xs font-bold text-orange-600 dark:text-orange-400 hover:underline"
                                        >
                                            Forgot Password?
                                        </Link>
                                    </div>
                                    <div className="relative">
                                        <Lock className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                        <input
                                            type={showPassword ? 'text' : 'password'}
                                            required
                                            placeholder="Enter your password"
                                            value={password}
                                            onChange={(e) => setPassword(e.target.value)}
                                            className="w-full rounded-2xl border border-slate-200 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/80 pl-11 pr-11 py-3.5 text-xs sm:text-sm font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:focus:bg-neutral-950 text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                        />
                                        <button
                                            type="button"
                                            onClick={() => setShowPassword((s) => !s)}
                                            className="absolute right-4 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-neutral-200"
                                            aria-label={showPassword ? 'Hide password' : 'Show password'}
                                        >
                                            {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                                        </button>
                                    </div>
                                </div>
                            )}
                        </>
                    )}

                    {biometricAvailable && !biometricEnabled && (
                        <label className="flex items-center gap-2.5 pt-1 cursor-pointer select-none">
                            <input
                                type="checkbox"
                                checked={biometricOptIn}
                                onChange={(e) => setBiometricOptIn(e.target.checked)}
                                className="h-4 w-4 rounded border-slate-300 text-orange-600 focus:ring-orange-500"
                            />
                            <span className="text-xs font-semibold text-gray-600 dark:text-neutral-300">
                                Use {biometricLabel} for faster sign-in next time
                            </span>
                        </label>
                    )}

                    {/* Primary Submit Button */}
                    <button
                        type="submit"
                        disabled={loading}
                        className="w-full py-3.5 rounded-2xl bg-neutral-900 hover:bg-black dark:bg-white dark:hover:bg-neutral-100 dark:text-black text-white font-bold text-sm shadow-md transition-all active:scale-[0.99] disabled:opacity-50 mt-3 flex items-center justify-center gap-2"
                    >
                        {loading ? (
                            <Loader2 className="w-5 h-5 animate-spin" />
                        ) : step === 'otp' ? (
                            'Verify Code'
                        ) : method === 'phone' ? (
                            'Send Code'
                        ) : (
                            'Log In'
                        )}
                    </button>
                </form>

                {/* Bottom Switcher */}
                <div className="mt-8 text-center text-xs text-gray-500 dark:text-neutral-400">
                    Don't have an account?{' '}
                    <Link
                        to="/signup"
                        state={{ from: (location.state as any)?.from }}
                        className="font-bold text-gray-900 dark:text-white hover:underline ml-1"
                    >
                        Sign up
                    </Link>
                </div>
            </div>
        </div>
    );
}
