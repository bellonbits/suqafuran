"use client";

import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { Mail, Lock, User as UserIcon, Phone, Eye, EyeOff, Loader2 } from 'lucide-react';
import { useAuthStore } from '@/store/useAuth';
import { authService } from '@/services/auth';
import { identifyUser, trackEvent, trackSignUp, trackAuthFunnel } from '@/lib/analytics';
import { formatE164Phone, extractApiError } from '@/lib/phone';
import { AuthShell, GoogleLogo, OtpVerifyScreen } from '@/components/auth/AuthShell';
import { useWebMCPAuth } from '@/hooks/useWebMCPAuth';

const COUNTRY_CODES = [
    { code: '+254', label: 'Kenya +254', flag: '🇰🇪' },
    { code: '+252', label: 'Somalia +252', flag: '🇸🇴' },
    { code: '+251', label: 'Ethiopia +251', flag: '🇪🇹' },
    { code: '+253', label: 'Djibouti +253', flag: '🇩🇯' },
];

export default function SignupPage() {
    const navigate = useNavigate();
    const location = useLocation();
    const { user, login: storeLogin } = useAuthStore();
    const fromState = (location.state as any)?.from;
    const from = fromState
        ? `${fromState.pathname || '/'}${fromState.search || ''}${fromState.hash || ''}`
        : '/';

    const [method, setMethod] = useState<'email' | 'phone'>('email');
    const [step, setStep] = useState<'form' | 'otp'>('form');

    const [fullName, setFullName] = useState('');
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [showPassword, setShowPassword] = useState(false);
    const [showConfirmPassword, setShowConfirmPassword] = useState(false);
    const [agreedTerms, setAgreedTerms] = useState(true);

    const [countryCode, setCountryCode] = useState('+254');
    const [localPhone, setLocalPhone] = useState('');
    const [otp, setOtp] = useState('');

    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [cooldown, setCooldown] = useState(0);

    const phone = formatE164Phone(countryCode, localPhone);

    useWebMCPAuth({
        page: 'signup',
        method,
        step,
        onSwitchMethod: (next) => {
            setMethod(next);
            setError('');
        },
    });

    useEffect(() => {
        trackAuthFunnel('signup_started', { source: 'signup_page', method: 'email' });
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
        trackEvent('Signup Completed', { method });
        trackSignUp({ method, user_role: (me as any).role });
        navigate(from, { replace: true });
    };

    const handleGoogleSignup = () => {
        window.location.href = authService.getGoogleLoginUrl(from);
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');

        if (step === 'form' && !agreedTerms) {
            setError('Please agree to the Terms & Conditions to continue.');
            return;
        }

        const cleanName = fullName.trim();
        const cleanEmail = email.trim().toLowerCase();
        const cleanOtp = otp.trim();

        if (step === 'form' && method === 'email') {
            if (password !== confirmPassword) {
                setError('Passwords do not match');
                trackAuthFunnel('signup_error', { method, source: 'signup_page', stage: 'validation', error_code: 'password_mismatch' });
                return;
            }
            if (password.length < 8) {
                setError('Password must be at least 8 characters');
                trackAuthFunnel('signup_error', { method, source: 'signup_page', stage: 'validation', error_code: 'password_too_short' });
                return;
            }
        }

        if (step === 'form') {
            trackAuthFunnel('signup_form_submitted', { method, source: 'signup_page' });
        }

        setLoading(true);

        try {
            if (method === 'email') {
                if (step === 'form') {
                    const ack = await authService.signupEmail({ full_name: cleanName, email: cleanEmail, password });
                    setCooldown(ack.cooldown_seconds || 60);
                    setStep('otp');
                    trackAuthFunnel('signup_otp_sent', { method: 'email', source: 'signup_page' });
                } else {
                    const { access_token } = await authService.verifyEmailOtp(cleanEmail, cleanOtp);
                    await finishLogin(access_token);
                }
            } else {
                if (step === 'form') {
                    const ack = await authService.signupPhone({ full_name: cleanName, phone });
                    setCooldown(ack.cooldown_seconds || 60);
                    setStep('otp');
                    trackAuthFunnel('signup_otp_sent', { method: 'phone', source: 'signup_page' });
                } else {
                    const { access_token } = await authService.verifyPhoneOtp(phone, cleanOtp);
                    await finishLogin(access_token);
                }
            }
        } catch (err: any) {
            const msg = extractApiError(err, 'Failed to create account. Please try again.');
            setError(msg);
            trackAuthFunnel('signup_error', {
                method,
                source: 'signup_page',
                stage: step,
                error_code: String(err?.response?.status || 'client_error'),
            });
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
            trackAuthFunnel('signup_otp_resent', { method, source: 'signup_page' });
        } catch (err: any) {
            setError(extractApiError(err, 'Failed to resend code'));
        }
    };

    if (step === 'otp') {
        return (
            <OtpVerifyScreen
                target={method === 'email' ? email : phone}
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
            title="Create Account"
            subtitle="Fill your information below or register with your social account."
            onBack={() => navigate(-1)}
        >
            {/* Social Quick Auth */}
            <div className="flex flex-col items-center gap-3 mb-5">
                <button
                    type="button"
                    onClick={handleGoogleSignup}
                    aria-label="Sign up with Google"
                    title="Sign up with Google"
                    className="w-12 h-12 rounded-full border border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 hover:bg-slate-50 dark:hover:bg-neutral-800 shadow-xs hover:shadow-md flex items-center justify-center transition-all active:scale-95"
                >
                    <GoogleLogo className="w-5 h-5" />
                </button>

                <div className="w-full flex items-center gap-3 pt-1">
                    <div className="h-px flex-1 bg-slate-200 dark:bg-neutral-800" />
                    <span className="text-[11px] font-semibold text-gray-400 dark:text-neutral-500">
                        Or sign up with
                    </span>
                    <div className="h-px flex-1 bg-slate-200 dark:bg-neutral-800" />
                </div>
            </div>

            {/* Method Switcher */}
            <div className="flex p-1 mb-5 rounded-xl bg-slate-100 dark:bg-neutral-900 border border-slate-200/70 dark:border-neutral-800">
                <button
                    type="button"
                    onClick={() => {
                        setMethod('email');
                        setError('');
                        trackAuthFunnel('signup_method_selected', { method: 'email', source: 'signup_page' });
                    }}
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
                    onClick={() => {
                        setMethod('phone');
                        setError('');
                        trackAuthFunnel('signup_method_selected', { method: 'phone', source: 'signup_page' });
                    }}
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
                {...({ toolname: 'suqafuran_sign_up', tooldescription: 'Create a new Suqafuran account' } as any)}
            >
                <div className="space-y-1.5">
                    <label htmlFor="signup-name" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                        Name
                    </label>
                    <div className="relative">
                        <UserIcon className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                        <input
                            id="signup-name"
                            type="text"
                            required
                            autoComplete="name"
                            placeholder="Ex. John Doe"
                            value={fullName}
                            onChange={(e) => setFullName(e.target.value)}
                            className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-4 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                        />
                    </div>
                </div>

                {method === 'email' ? (
                    <>
                        <div className="space-y-1.5">
                            <label htmlFor="signup-email" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                Email
                            </label>
                            <div className="relative">
                                <Mail className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                <input
                                    id="signup-email"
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

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                            <div className="space-y-1.5">
                                <label htmlFor="signup-password" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                    Password
                                </label>
                                <div className="relative">
                                    <Lock className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                    <input
                                        id="signup-password"
                                        type={showPassword ? 'text' : 'password'}
                                        required
                                        minLength={8}
                                        autoComplete="new-password"
                                        placeholder="At least 8 characters"
                                        value={password}
                                        onChange={(e) => setPassword(e.target.value)}
                                        className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-10 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                    />
                                    <button
                                        type="button"
                                        onClick={() => setShowPassword((s) => !s)}
                                        className="absolute right-3.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-neutral-200"
                                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                                    >
                                        {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                                    </button>
                                </div>
                            </div>

                            <div className="space-y-1.5">
                                <label htmlFor="signup-confirm-password" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                                    Confirm Password
                                </label>
                                <div className="relative">
                                    <Lock className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                                    <input
                                        id="signup-confirm-password"
                                        type={showConfirmPassword ? 'text' : 'password'}
                                        required
                                        minLength={8}
                                        autoComplete="new-password"
                                        placeholder="Re-enter password"
                                        value={confirmPassword}
                                        onChange={(e) => setConfirmPassword(e.target.value)}
                                        className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-10 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                                    />
                                    <button
                                        type="button"
                                        onClick={() => setShowConfirmPassword((s) => !s)}
                                        className="absolute right-3.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-neutral-200"
                                        aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                                    >
                                        {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                                    </button>
                                </div>
                            </div>
                        </div>
                    </>
                ) : (
                    <div className="space-y-1.5">
                        <label htmlFor="signup-phone" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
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
                                    id="signup-phone"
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

                <label className="flex items-center gap-2.5 pt-1 cursor-pointer select-none">
                    <input
                        type="checkbox"
                        checked={agreedTerms}
                        onChange={(e) => setAgreedTerms(e.target.checked)}
                        className="h-4 w-4 rounded border-slate-300 text-[#0078E8] focus:ring-[#0078E8]"
                    />
                    <span className="text-xs font-medium text-gray-600 dark:text-neutral-300">
                        Agree with{' '}
                        <Link to="/terms-of-use" className="font-bold text-[#0078E8] dark:text-sky-400 hover:underline">
                            Terms &amp; Condition
                        </Link>
                    </span>
                </label>

                <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white font-bold text-sm shadow-md shadow-sky-500/25 transition-all active:scale-[0.99] disabled:opacity-50 mt-2 flex items-center justify-center gap-2"
                >
                    {loading ? (
                        <Loader2 className="w-5 h-5 animate-spin" />
                    ) : (
                        'Sign Up'
                    )}
                </button>
            </form>

            <div className="mt-7 text-center text-xs text-gray-500 dark:text-neutral-400">
                Already have an account?{' '}
                <Link
                    to="/login"
                    className="font-bold text-[#0078E8] dark:text-sky-400 hover:underline"
                >
                    Sign In
                </Link>
            </div>
        </AuthShell>
    );
}
