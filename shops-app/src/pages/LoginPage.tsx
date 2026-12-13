"use client";

import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { Mail, Lock, Phone, Eye, EyeOff, Loader2, Fingerprint } from 'lucide-react';
import { Capacitor } from '@capacitor/core';
import { useAuthStore } from '@/store/useAuth';
import { authService } from '@/services/auth';
import { biometricService } from '@/services/biometric';
import { identifyUser, trackEvent, trackLogin } from '@/lib/analytics';
import { formatE164Phone, extractApiError } from '@/lib/phone';
import { AuthShell, GoogleLogo, OtpVerifyScreen } from '@/components/auth/AuthShell';
import { useWebMCPAuth } from '@/hooks/useWebMCPAuth';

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

    useWebMCPAuth({
        page: 'login',
        method,
        step,
        onSwitchMethod: (next) => {
            setMethod(next);
            setError('');
        },
    });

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

    const handleGoogleLogin = () => {
        window.location.href = authService.getGoogleLoginUrl(from);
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

    if (step === 'otp') {
        return (
            <OtpVerifyScreen
                target={phone}
                code={otp}
                onChangeCode={setOtp}
                onSubmit={handleSubmit}
                onBack={() => {
                    setStep('form');
                    setOtp('');
                    setError('');
                }}
                onResend={handleResend}
                cooldown={cooldown}
                loading={loading}
                error={error}
                submitLabel="Verify"
            />
        );
    }

    return (
        <AuthShell
            title="Let's get you Login!"
            subtitle="Hi! Welcome back, you've been missed"
            onBack={() => navigate(-1)}
        >
            {/* Social + Biometric Quick Auth */}
            <div className="flex flex-col items-center gap-3 mb-5">
                <div className="flex items-center justify-center gap-4">
                    <button
                        type="button"
                        onClick={handleGoogleLogin}
                        aria-label="Continue with Google"
                        title="Continue with Google"
                        className="w-12 h-12 rounded-full border border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 hover:bg-slate-50 dark:hover:bg-neutral-800 shadow-xs hover:shadow-md flex items-center justify-center transition-all active:scale-95"
                    >
                        <GoogleLogo className="w-5 h-5" />
                    </button>

                    {biometricEnabled && (
                        <button
                            type="button"
                            onClick={handleBiometricLogin}
                            disabled={biometricLoading}
                            aria-label={`Sign in with ${biometricLabel}`}
                            title={`Sign in with ${biometricLabel}`}
                            className="h-12 px-4 rounded-full border border-slate-200 dark:border-neutral-800 bg-slate-50 dark:bg-neutral-900 hover:bg-slate-100 dark:hover:bg-neutral-800 font-bold text-xs text-gray-800 dark:text-neutral-100 flex items-center gap-2 shadow-xs transition-all disabled:opacity-50"
                        >
                            {biometricLoading ? (
                                <Loader2 className="w-4 h-4 animate-spin text-[#0078E8]" />
                            ) : (
                                <Fingerprint className="w-4 h-4 text-[#0078E8]" />
                            )}
                            <span>{biometricLabel}</span>
                        </button>
                    )}
                </div>

                {biometricEnabled && (
                    <button
                        type="button"
                        onClick={handleDisableBiometric}
                        className="text-[11px] font-semibold text-gray-400 hover:text-gray-600 dark:hover:text-neutral-300"
                    >
                        Turn off biometric sign-in
                    </button>
                )}

                <div className="w-full flex items-center gap-3 pt-1">
                    <div className="h-px flex-1 bg-slate-200 dark:bg-neutral-800" />
                    <span className="text-[11px] font-semibold text-gray-400 dark:text-neutral-500">
                        Or sign in with
                    </span>
                    <div className="h-px flex-1 bg-slate-200 dark:bg-neutral-800" />
                </div>
            </div>

            {/* Method Switcher */}
            <div className="flex p-1 mb-5 rounded-xl bg-slate-100 dark:bg-neutral-900 border border-slate-200/70 dark:border-neutral-800">
                <button
                    type="button"
                    onClick={() => { setMethod('email'); setError(''); }}
                    className={`flex-1 py-2 rounded-lg text-xs font-bold transition-all ${
                        method === 'email'
                            ? 'bg-white dark:bg-neutral-800 text-gray-900 dark:text-white shadow-xs'
                            : 'text-gray-500 dark:text-neutral-400 hover:text-gray-800'
                    }`}
                >
                    Email
                </button>
                <button
                    type="button"
                    onClick={() => { setMethod('phone'); setError(''); }}
                    className={`flex-1 py-2 rounded-lg text-xs font-bold transition-all ${
                        method === 'phone'
                            ? 'bg-white dark:bg-neutral-800 text-gray-900 dark:text-white shadow-xs'
                            : 'text-gray-500 dark:text-neutral-400 hover:text-gray-800'
                    }`}
                >
                    Phone Number
                </button>
            </div>

            {error && (
                <div className="mb-4 p-3.5 rounded-2xl bg-red-50 dark:bg-red-950/30 border border-red-200/80 dark:border-red-900/50 text-red-600 dark:text-red-400 text-xs font-bold">
                    {error}
                </div>
            )}

            <form
                onSubmit={handleSubmit}
                className="space-y-4"
                {...({ toolname: 'suqafuran_sign_in', tooldescription: 'Sign in to Suqafuran marketplace' } as any)}
            >
                {method === 'email' ? (
                    <>
                        <div className="space-y-1.5">
                            <label htmlFor="login-email" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                Email
                            </label>
                            <div className="relative">
                                <Mail className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                <input
                                    id="login-email"
                                    type="email"
                                    required
                                    autoComplete="email"
                                    placeholder="example@gmail.com"
                                    value={email}
                                    onChange={(e) => setEmail(e.target.value)}
                                    className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-4 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                />
                            </div>
                        </div>

                        <div className="space-y-1.5">
                            <label htmlFor="login-password" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                Password
                            </label>
                            <div className="relative">
                                <Lock className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                <input
                                    id="login-password"
                                    type={showPassword ? 'text' : 'password'}
                                    required
                                    autoComplete="current-password"
                                    placeholder="Enter your password"
                                    value={password}
                                    onChange={(e) => setPassword(e.target.value)}
                                    className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-11 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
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
                            <div className="flex justify-end pt-1">
                                <Link
                                    to="/reset-password"
                                    className="text-xs font-bold text-[#0078E8] dark:text-sky-400 hover:underline"
                                >
                                    Forgot Password?
                                </Link>
                            </div>
                        </div>
                    </>
                ) : (
                    <div className="space-y-1.5">
                        <label htmlFor="login-phone" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                            Phone Number
                        </label>
                        <div className="flex gap-2">
                            <select
                                aria-label="Country code"
                                value={countryCode}
                                onChange={(e) => setCountryCode(e.target.value)}
                                className="rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] px-2.5 py-3.5 text-xs font-bold outline-none text-gray-800 dark:text-neutral-100"
                            >
                                {COUNTRY_CODES.map((c) => (
                                    <option key={c.code} value={c.code}>{c.label}</option>
                                ))}
                            </select>
                            <div className="relative flex-1">
                                <Phone className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                <input
                                    id="login-phone"
                                    type="tel"
                                    required
                                    autoComplete="tel-national"
                                    placeholder="712345678"
                                    value={localPhone}
                                    onChange={(e) => setLocalPhone(e.target.value)}
                                    className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-4 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                />
                            </div>
                        </div>
                    </div>
                )}

                {biometricAvailable && !biometricEnabled && (
                    <label className="flex items-center gap-2.5 pt-1 cursor-pointer select-none">
                        <input
                            type="checkbox"
                            checked={biometricOptIn}
                            onChange={(e) => setBiometricOptIn(e.target.checked)}
                            className="h-4 w-4 rounded border-slate-300 text-[#0078E8] focus:ring-[#0078E8]"
                        />
                        <span className="text-xs font-semibold text-gray-600 dark:text-neutral-300">
                            Use {biometricLabel} for faster sign-in next time
                        </span>
                    </label>
                )}

                <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white font-bold text-sm shadow-md shadow-sky-500/25 transition-all active:scale-[0.99] disabled:opacity-50 mt-2 flex items-center justify-center gap-2"
                >
                    {loading ? (
                        <Loader2 className="w-5 h-5 animate-spin" />
                    ) : method === 'phone' ? (
                        'Send Code'
                    ) : (
                        'Sign In'
                    )}
                </button>
            </form>

            <div className="mt-7 text-center text-xs text-gray-500 dark:text-neutral-400">
                Don't have an account?{' '}
                <Link
                    to="/signup"
                    className="font-bold text-[#0078E8] dark:text-sky-400 hover:underline"
                >
                    Sign Up
                </Link>
            </div>
        </AuthShell>
    );
}
