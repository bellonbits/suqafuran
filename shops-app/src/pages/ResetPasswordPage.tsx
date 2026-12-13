"use client";

import React, { useState } from 'react';
import { Mail, Lock, Loader2, Eye, EyeOff, CheckCircle2 } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { authService } from '@/services/auth';
import { AuthShell, OtpVerifyScreen } from '@/components/auth/AuthShell';
import { useWebMCPAuth } from '@/hooks/useWebMCPAuth';

type Step = 'email' | 'code' | 'password' | 'success';

export default function ResetPasswordPage() {
    const navigate = useNavigate();
    const [step, setStep] = useState<Step>('email');
    const [email, setEmail] = useState('');
    const [code, setCode] = useState('');
    const [password, setPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [showPassword, setShowPassword] = useState(false);
    const [showConfirm, setShowConfirm] = useState(false);

    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [cooldown, setCooldown] = useState(0);

    useWebMCPAuth({
        page: 'reset-password',
        step,
    });

    React.useEffect(() => {
        if (cooldown <= 0) return;
        const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
        return () => clearTimeout(t);
    }, [cooldown]);

    const handleRequestCode = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');
        setLoading(true);

        try {
            const response = await authService.requestPasswordReset(email.trim().toLowerCase());
            setCooldown(response.cooldown_seconds || 60);
            setStep('code');
        } catch (err: any) {
            setError(err?.response?.data?.detail || 'Failed to send reset code');
        } finally {
            setLoading(false);
        }
    };

    const handleVerifyCode = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');
        setLoading(true);

        try {
            await authService.verifyPasswordResetCode(email.trim().toLowerCase(), code);
            setStep('password');
        } catch (err: any) {
            setError(err?.response?.data?.detail || err?.message || 'Invalid or expired code');
        } finally {
            setLoading(false);
        }
    };

    const handleResetPassword = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');

        if (password !== confirmPassword) {
            setError('Passwords do not match');
            return;
        }

        if (password.length < 8) {
            setError('Password must be at least 8 characters');
            return;
        }

        setLoading(true);

        try {
            await authService.resetPassword(email.trim().toLowerCase(), code, password);
            setStep('success');
        } catch (err: any) {
            setError(err?.response?.data?.detail || 'Failed to reset password');
        } finally {
            setLoading(false);
        }
    };

    const handleResendCode = async () => {
        if (cooldown > 0) return;
        setError('');
        setLoading(true);

        try {
            const response = await authService.requestPasswordReset(email.trim().toLowerCase());
            setCooldown(response.cooldown_seconds || 60);
        } catch (err: any) {
            setError(err?.response?.data?.detail || 'Failed to resend code');
        } finally {
            setLoading(false);
        }
    };

    if (step === 'code') {
        return (
            <OtpVerifyScreen
                target={email}
                code={code}
                onChangeCode={setCode}
                onSubmit={handleVerifyCode}
                onBack={() => {
                    setStep('email');
                    setCode('');
                    setError('');
                }}
                onResend={handleResendCode}
                cooldown={cooldown}
                loading={loading}
                error={error}
                submitLabel="Verify"
            />
        );
    }

    const subtitle =
        step === 'email'
            ? 'Enter your email address to receive a verification code'
            : step === 'password'
            ? 'Create a strong new password for your account'
            : 'Your password has been updated';

    return (
        <AuthShell
            title={step === 'success' ? 'All Done!' : 'Reset Password'}
            subtitle={subtitle}
            onBack={() => (step === 'password' ? setStep('code') : navigate('/login'))}
        >
            {error && (
                <div className="mb-4 p-3.5 rounded-2xl bg-red-50 dark:bg-red-950/30 border border-red-200/80 dark:border-red-900/50 text-red-600 dark:text-red-400 text-xs font-bold">
                    {error}
                </div>
            )}

            {step === 'email' && (
                <form onSubmit={handleRequestCode} className="space-y-4">
                    <div className="space-y-1.5">
                        <label htmlFor="reset-email" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                            Email Address
                        </label>
                        <div className="relative">
                            <Mail className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                            <input
                                id="reset-email"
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

                    <button
                        type="submit"
                        disabled={loading}
                        className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white font-bold text-sm shadow-md shadow-sky-500/25 transition-all active:scale-[0.99] disabled:opacity-50 mt-2 flex items-center justify-center"
                    >
                        {loading ? <Loader2 className="h-5 w-5 animate-spin" /> : 'Send Reset Code'}
                    </button>
                </form>
            )}

            {step === 'password' && (
                <form onSubmit={handleResetPassword} className="space-y-4">
                    <div className="space-y-1.5">
                        <label htmlFor="reset-new-password" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                            New Password
                        </label>
                        <div className="relative">
                            <Lock className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                            <input
                                id="reset-new-password"
                                type={showPassword ? 'text' : 'password'}
                                required
                                minLength={8}
                                autoComplete="new-password"
                                placeholder="At least 8 characters"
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
                    </div>

                    <div className="space-y-1.5">
                        <label htmlFor="reset-confirm-password" className="text-xs font-bold text-gray-700 dark:text-neutral-300">
                            Confirm Password
                        </label>
                        <div className="relative">
                            <Lock className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                            <input
                                id="reset-confirm-password"
                                type={showConfirm ? 'text' : 'password'}
                                required
                                minLength={8}
                                autoComplete="new-password"
                                placeholder="Confirm your password"
                                value={confirmPassword}
                                onChange={(e) => setConfirmPassword(e.target.value)}
                                className="w-full rounded-xl bg-slate-100/90 dark:bg-neutral-900 border border-transparent focus:border-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 pl-11 pr-11 py-3.5 text-sm font-medium outline-none text-gray-900 dark:text-white transition-all placeholder:text-gray-400"
                            />
                            <button
                                type="button"
                                onClick={() => setShowConfirm((s) => !s)}
                                className="absolute right-4 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-neutral-200"
                                aria-label={showConfirm ? 'Hide confirm password' : 'Show confirm password'}
                            >
                                {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                            </button>
                        </div>
                    </div>

                    <button
                        type="submit"
                        disabled={loading}
                        className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white font-bold text-sm shadow-md shadow-sky-500/25 transition-all active:scale-[0.99] disabled:opacity-50 mt-2 flex items-center justify-center"
                    >
                        {loading ? <Loader2 className="h-5 w-5 animate-spin" /> : 'Reset Password'}
                    </button>
                </form>
            )}

            {step === 'success' && (
                <div className="space-y-6 text-center py-4">
                    <div className="mx-auto w-16 h-16 bg-emerald-50 dark:bg-emerald-950/30 rounded-full flex items-center justify-center text-emerald-600 dark:text-emerald-400">
                        <CheckCircle2 className="w-9 h-9" />
                    </div>

                    <div>
                        <h2 className="text-xl font-black text-gray-900 dark:text-neutral-50">Password Reset</h2>
                        <p className="text-sm text-gray-600 dark:text-neutral-300 mt-2">
                            Your password has been successfully reset. You can now sign in with your new password.
                        </p>
                    </div>

                    <Link
                        to="/login"
                        className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white text-sm font-bold flex items-center justify-center shadow-md shadow-sky-500/25 transition-all"
                    >
                        Sign In Now
                    </Link>
                </div>
            )}

            {step !== 'success' && (
                <p className="text-xs text-gray-500 dark:text-neutral-400 text-center font-medium mt-7">
                    <Link to="/login" className="text-[#0078E8] dark:text-sky-400 hover:underline font-bold">
                        Back to Sign In
                    </Link>
                </p>
            )}
        </AuthShell>
    );
}
