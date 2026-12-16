"use client";

import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { X, Mail, Lock, User as UserIcon, Phone, Loader2, RotateCw, Eye, EyeOff } from 'lucide-react';
import { useAuthModal } from '../../store/useAuthModal';
import { useAuthStore } from '../../store/useAuth';
import { authService } from '../../services/auth';
import { identifyUser, trackEvent, trackLogin, trackSignUp, trackAuthFunnel } from '../../lib/analytics';
import { formatE164Phone, extractApiError } from '../../lib/phone';
import { GoogleLogo, OtpCodeInput } from '../auth/AuthShell';

type Method = 'email' | 'phone';
type Step = 'form' | 'otp';

const COUNTRY_CODES = [
    { code: '+252', label: 'Somalia +252', flag: '🇸🇴' },
    { code: '+254', label: 'Kenya +254', flag: '🇰🇪' },
    { code: '+251', label: 'Ethiopia +251', flag: '🇪🇹' },
    { code: '+253', label: 'Djibouti +253', flag: '🇩🇯' },
];

export const AuthModal: React.FC = () => {
    const navigate = useNavigate();
    const { isOpen, mode, open, close } = useAuthModal();
    const { login: storeLogin } = useAuthStore();

    const [method, setMethod] = useState<Method>('email');
    const [step, setStep] = useState<Step>('form');

    const [fullName, setFullName] = useState('');
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [showPassword, setShowPassword] = useState(false);
    const [countryCode, setCountryCode] = useState('+254');
    const [localPhone, setLocalPhone] = useState('');
    const [otp, setOtp] = useState('');

    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [cooldown, setCooldown] = useState(0);

    const phone = formatE164Phone(countryCode, localPhone);

    // Reset transient state whenever the modal opens or the user switches mode/method
    useEffect(() => {
        if (isOpen) {
            setStep('form');
            setOtp('');
            setError('');
            setPassword('');
            trackAuthFunnel('auth_modal_opened', { mode, method, source: 'auth_modal' });
            if (mode === 'signup') {
                trackAuthFunnel('signup_started', { method, source: 'auth_modal' });
            }
        }
    }, [isOpen, mode, method]);

    useEffect(() => {
        if (cooldown <= 0) return;
        const t = setTimeout(() => setCooldown(c => c - 1), 1000);
        return () => clearTimeout(t);
    }, [cooldown]);

    // Dismiss on Escape key (Modern Web Guidance)
    useEffect(() => {
        if (!isOpen) return;
        const handleKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                close();
            }
        };
        window.addEventListener('keydown', handleKeyDown);
        return () => window.removeEventListener('keydown', handleKeyDown);
    }, [isOpen, close]);

    if (!isOpen) return null;

    const finishLogin = async (token: string) => {
        const user = await authService.getMe(token);
        storeLogin(user, token);
        identifyUser(user);
        trackEvent(mode === 'signup' ? 'Signup Completed' : 'Login', { method });
        if (mode === 'signup') {
            trackSignUp({ method, user_role: (user as any).role });
        } else {
            trackLogin({ method, user_role: (user as any).role });
        }
        close();
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');

        const cleanName = fullName.trim();
        const cleanEmail = email.trim().toLowerCase();
        const cleanOtp = otp.trim();

        if (mode === 'signup' && step === 'form') {
            trackAuthFunnel('signup_form_submitted', { method, source: 'auth_modal' });
        }

        setLoading(true);
        try {
            if (mode === 'signin' && method === 'email') {
                const { access_token } = await authService.loginWithPassword(cleanEmail, password);
                await finishLogin(access_token);
            } else if (mode === 'signin' && method === 'phone') {
                if (step === 'form') {
                    const ack = await authService.requestPhoneOtp(phone);
                    setCooldown(ack.cooldown_seconds || 60);
                    setStep('otp');
                } else {
                    const { access_token } = await authService.verifyPhoneOtp(phone, cleanOtp);
                    await finishLogin(access_token);
                }
            } else if (mode === 'signup' && method === 'email') {
                if (step === 'form') {
                    const ack = await authService.signupEmail({ full_name: cleanName, email: cleanEmail, password });
                    setCooldown(ack.cooldown_seconds || 60);
                    setStep('otp');
                    trackAuthFunnel('signup_otp_sent', { method: 'email', source: 'auth_modal' });
                } else {
                    const { access_token } = await authService.verifyEmailOtp(cleanEmail, cleanOtp);
                    await finishLogin(access_token);
                }
            } else if (mode === 'signup' && method === 'phone') {
                if (step === 'form') {
                    const ack = await authService.signupPhone({ full_name: cleanName, phone });
                    setCooldown(ack.cooldown_seconds || 60);
                    setStep('otp');
                    trackAuthFunnel('signup_otp_sent', { method: 'phone', source: 'auth_modal' });
                } else {
                    const { access_token } = await authService.verifyPhoneOtp(phone, cleanOtp);
                    await finishLogin(access_token);
                }
            }
        } catch (err: any) {
            setError(extractApiError(err, 'Something went wrong. Please try again.'));
            if (mode === 'signup') {
                trackAuthFunnel('signup_error', {
                    method,
                    source: 'auth_modal',
                    stage: step,
                    error_code: String(err?.response?.status || 'client_error'),
                });
            }
        } finally {
            setLoading(false);
        }
    };

    const handleResend = async () => {
        if (cooldown > 0) return;
        setError('');
        try {
            const ack = method === 'email'
                ? await authService.requestEmailOtp(email.trim().toLowerCase())
                : await authService.requestPhoneOtp(phone);
            setCooldown(ack.cooldown_seconds || 60);
            if (mode === 'signup') {
                trackAuthFunnel('signup_otp_resent', { method, source: 'auth_modal' });
            }
        } catch (err: any) {
            setError(extractApiError(err, 'Failed to resend code'));
        }
    };

    return (
        <div 
            className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/60 backdrop-blur-sm p-4 overscroll-contain"
            onClick={close}
            role="dialog"
            aria-modal="true"
            aria-labelledby="auth-modal-title"
            style={{ overscrollBehavior: 'contain' }}
        >
            <div
                onClick={(e) => e.stopPropagation()}
                className="w-full max-w-md rounded-[28px] bg-white dark:bg-neutral-950 border border-gray-100 dark:border-neutral-800 shadow-2xl overflow-hidden max-h-[90vh] overflow-y-auto animate-scale-in"
            >
                {/* Branded Suqafuran Header */}
                <div className="relative bg-gradient-to-br from-[#eef7ff] via-[#e2f1ff] to-[#fff7ed] dark:from-neutral-900 dark:via-neutral-900 dark:to-neutral-950 px-6 pt-5 pb-10 text-center text-slate-900 dark:text-white border-b border-sky-100 dark:border-neutral-800">
                    <button
                        onClick={close}
                        className="absolute right-4 top-4 w-8 h-8 rounded-full bg-white/80 hover:bg-white dark:bg-neutral-800 dark:hover:bg-neutral-700 border border-slate-200/80 dark:border-neutral-700 flex items-center justify-center text-slate-600 dark:text-neutral-200 transition-colors"
                        aria-label="Close"
                    >
                        <X className="h-4 w-4" />
                    </button>
                    <img src="/icon1.png" alt="Suqafuran" className="h-8 w-auto object-contain mx-auto mb-3" />
                    <h2 id="auth-modal-title" className="text-xl font-black text-slate-900 dark:text-white">
                        {step === 'otp' ? 'Verify Code' : mode === 'signin' ? "Let's get you Login!" : 'Create Account'}
                    </h2>
                    <p className="text-xs text-slate-600 dark:text-neutral-300 mt-1">
                        {step === 'otp'
                            ? `Enter the code sent to ${method === 'email' ? email : phone}`
                            : mode === 'signin'
                            ? "Hi! Welcome back, you've been missed"
                            : 'Fill your information below or register with Google.'}
                    </p>
                </div>

                <div className="relative -mt-5 rounded-t-[24px] bg-white dark:bg-neutral-950 p-6 space-y-5">
                    {step === 'form' && (
                        <div className="flex flex-col items-center gap-2.5">
                            <button
                                type="button"
                                onClick={() => {
                                    const returnTo = typeof window !== 'undefined' ? window.location.pathname + window.location.search : '/';
                                    authService.startGoogleLogin(returnTo);
                                }}
                                aria-label="Continue with Google"
                                title="Continue with Google"
                                className="w-11 h-11 rounded-full border border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 hover:bg-slate-50 dark:hover:bg-neutral-800 shadow-xs flex items-center justify-center transition-all"
                            >
                                <GoogleLogo className="w-5 h-5" />
                            </button>
                            <div className="w-full flex items-center gap-3">
                                <div className="h-px flex-1 bg-slate-200 dark:bg-neutral-800" />
                                <span className="text-[11px] font-semibold text-gray-400">
                                    {mode === 'signin' ? 'Or sign in with' : 'Or sign up with'}
                                </span>
                                <div className="h-px flex-1 bg-slate-200 dark:bg-neutral-800" />
                            </div>
                        </div>
                    )}

                {/* Mode Switcher */}
                <div className="flex p-1 rounded-xl bg-slate-100 dark:bg-neutral-900 border border-slate-200/70 dark:border-neutral-800">
                    {(['signin', 'signup'] as const).map(m => (
                        <button
                            key={m}
                            onClick={() => open(m)}
                            className={`flex-1 py-2 rounded-xl text-xs font-bold transition-all ${
                                mode === m
                                    ? 'bg-white dark:bg-neutral-800 text-gray-950 dark:text-white shadow-sm'
                                    : 'text-gray-500 dark:text-neutral-400 hover:text-gray-800'
                            }`}
                        >
                            {m === 'signin' ? 'Sign In' : 'Sign Up'}
                        </button>
                    ))}
                </div>

                {/* Method Switcher */}
                {step === 'form' && (
                    <div className="flex gap-2">
                        {(['email', 'phone'] as const).map(m => (
                            <button
                                key={m}
                                onClick={() => setMethod(m)}
                                className={`flex-1 flex items-center justify-center gap-1.5 py-2.5 rounded-2xl text-xs font-bold border transition-all cursor-pointer ${
                                    method === m
                                        ? 'border-orange-500 bg-orange-50/50 text-orange-600 dark:text-orange-400 dark:border-orange-500 dark:bg-orange-950/20'
                                        : 'border-slate-200 text-gray-500 dark:border-neutral-800 dark:text-neutral-400 hover:border-slate-300'
                                }`}
                            >
                                {m === 'email' ? <Mail className="h-3.5 w-3.5" /> : <Phone className="h-3.5 w-3.5" />}
                                {m === 'email' ? 'Email' : 'Phone'}
                            </button>
                        ))}
                    </div>
                )}

                {error && (
                    <div className="bg-red-50 text-red-500 text-xs font-bold p-3 rounded-2xl border border-red-100 dark:bg-red-950/20 dark:border-red-900/30">
                        {error}
                    </div>
                )}

                <form onSubmit={handleSubmit} className="space-y-3.5">
                    {step === 'otp' ? (
                        <div className="space-y-3">
                            <div>
                                <label className="text-xs font-bold text-gray-600 dark:text-neutral-300 block mb-1">
                                    Verification Code
                                </label>
                                <p className="text-[10px] text-gray-500 dark:text-neutral-400 mb-2">
                                    We sent a code to <span className="font-bold text-gray-800 dark:text-neutral-200">{method === 'email' ? email.trim() : phone}</span>
                                    {method === 'email' && ' (check Spam/Junk if not in Inbox)'}.
                                </p>
                            </div>
                            <OtpCodeInput value={otp} onChange={setOtp} length={6} disabled={loading} />
                            <div className="flex items-center justify-between pt-1">
                                <button
                                    type="button"
                                    onClick={() => { setStep('form'); setOtp(''); setError(''); }}
                                    className="text-[11px] font-semibold text-gray-500 dark:text-neutral-400 hover:text-gray-800 dark:hover:text-neutral-200 underline"
                                >
                                    Change {method === 'email' ? 'email' : 'phone'}
                                </button>
                                <button
                                    type="button"
                                    onClick={handleResend}
                                    disabled={cooldown > 0}
                                    className="flex items-center gap-1 text-[11px] font-bold text-orange-600 dark:text-orange-400 hover:underline disabled:text-gray-400 disabled:dark:text-neutral-300 disabled:cursor-not-allowed"
                                >
                                    {cooldown > 0 ? (
                                        `Resend in ${cooldown}s`
                                    ) : (
                                        <>
                                            <RotateCw className="h-3 w-3" />
                                            Resend code
                                        </>
                                    )}
                                </button>
                            </div>
                        </div>
                    ) : (
                        <>
                            {mode === 'signup' && (
                                <div className="space-y-1.5">
                                    <label className="text-xs font-bold text-gray-600 dark:text-neutral-300">Full Name</label>
                                    <div className="relative">
                                        <UserIcon className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                                        <input
                                            type="text"
                                            required
                                            placeholder="Enter your full name..."
                                            value={fullName}
                                            onChange={(e) => setFullName(e.target.value)}
                                            className="w-full rounded-2xl border border-gray-200 dark:border-neutral-800 bg-slate-50 dark:bg-black pl-11 pr-4 py-3 text-xs font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:text-neutral-50"
                                        />
                                    </div>
                                </div>
                            )}

                            {method === 'email' ? (
                                <div className="space-y-1.5">
                                    <label className="text-xs font-bold text-gray-600 dark:text-neutral-300">Email Address</label>
                                    <div className="relative">
                                        <Mail className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                                        <input
                                            type="email"
                                            required
                                            placeholder="Enter your email..."
                                            value={email}
                                            onChange={(e) => setEmail(e.target.value)}
                                            className="w-full rounded-2xl border border-gray-200 dark:border-neutral-800 bg-slate-50 dark:bg-black pl-11 pr-4 py-3 text-xs font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:text-neutral-50"
                                        />
                                    </div>
                                </div>
                            ) : (
                                <div className="space-y-1.5">
                                    <label className="text-xs font-bold text-gray-600 dark:text-neutral-300">Mobile Number</label>
                                    <div className="flex gap-2">
                                        <select
                                            value={countryCode}
                                            onChange={(e) => setCountryCode(e.target.value)}
                                            className="rounded-2xl border border-gray-200 dark:border-neutral-800 bg-slate-50 dark:bg-black px-2.5 text-xs font-bold outline-none focus:ring-2 focus:ring-orange-500 dark:text-neutral-50"
                                        >
                                            {COUNTRY_CODES.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}
                                        </select>
                                        <div className="relative flex-1">
                                            <Phone className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                                            <input
                                                type="tel"
                                                required
                                                placeholder="712345678"
                                                value={localPhone}
                                                onChange={(e) => setLocalPhone(e.target.value)}
                                                className="w-full rounded-2xl border border-gray-200 dark:border-neutral-800 bg-slate-50 dark:bg-black pl-11 pr-4 py-3 text-xs font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:text-neutral-50"
                                            />
                                        </div>
                                    </div>
                                </div>
                            )}

                            {mode === 'signin' && method === 'email' && (
                                <div className="space-y-1.5">
                                    <div className="flex items-center justify-between">
                                        <label className="text-xs font-bold text-gray-600 dark:text-neutral-300">Password</label>
                                        <button
                                            type="button"
                                            onClick={() => { close(); navigate('/reset-password'); }}
                                            className="text-xs font-bold text-orange-600 dark:text-orange-400 hover:underline"
                                        >
                                            Forgot Password?
                                        </button>
                                    </div>
                                    <div className="relative">
                                        <Lock className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                                        <input
                                            type={showPassword ? 'text' : 'password'}
                                            required
                                            placeholder="Enter your password..."
                                            value={password}
                                            onChange={(e) => setPassword(e.target.value)}
                                            className="w-full rounded-2xl border border-gray-200 dark:border-neutral-800 bg-slate-50 dark:bg-black pl-11 pr-11 py-3 text-xs font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:text-neutral-50"
                                        />
                                        <button
                                            type="button"
                                            onClick={() => setShowPassword(s => !s)}
                                            className="absolute right-4 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-neutral-200"
                                            aria-label={showPassword ? 'Hide password' : 'Show password'}
                                        >
                                            {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                                        </button>
                                    </div>
                                </div>
                            )}

                            {mode === 'signup' && method === 'email' && (
                                <div className="space-y-1.5">
                                    <label className="text-xs font-bold text-gray-600 dark:text-neutral-300">Password</label>
                                    <div className="relative">
                                        <Lock className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                                        <input
                                            type={showPassword ? 'text' : 'password'}
                                            required
                                            minLength={8}
                                            placeholder="At least 8 characters"
                                            value={password}
                                            onChange={(e) => setPassword(e.target.value)}
                                            className="w-full rounded-2xl border border-gray-200 dark:border-neutral-800 bg-slate-50 dark:bg-black pl-11 pr-11 py-3 text-xs font-semibold outline-none focus:ring-2 focus:ring-orange-500 focus:bg-white dark:text-neutral-50"
                                        />
                                        <button
                                            type="button"
                                            onClick={() => setShowPassword(s => !s)}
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

                    <button
                        type="submit"
                        disabled={loading}
                        className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white font-bold text-xs sm:text-sm shadow-md shadow-sky-500/25 transition-all active:scale-[0.99] disabled:opacity-50 mt-2 flex items-center justify-center gap-2"
                    >
                        {loading ? (
                            <Loader2 className="h-5 w-5 animate-spin" />
                        ) : step === 'otp' ? (
                            <span>Verify &amp; Continue</span>
                        ) : mode === 'signin' && method === 'phone' ? (
                            <span>Send Code</span>
                        ) : mode === 'signup' ? (
                            <span>Sign Up</span>
                        ) : (
                            <span>Sign In</span>
                        )}
                    </button>
                </form>

                <div className="text-center text-xs text-gray-500 dark:text-neutral-400 pt-2">
                    {mode === 'signin' ? (
                        <>
                            Don't have an account?{' '}
                            <button
                                type="button"
                                onClick={() => open('signup')}
                                className="font-bold text-[#0078E8] dark:text-sky-400 hover:underline ml-1"
                            >
                                Sign up
                            </button>
                        </>
                    ) : (
                        <>
                            Already have an account?{' '}
                            <button
                                type="button"
                                onClick={() => open('signin')}
                                className="font-bold text-[#0078E8] dark:text-sky-400 hover:underline ml-1"
                            >
                                Sign in
                            </button>
                        </>
                    )}
                </div>
                </div>
            </div>
        </div>
    );
};
