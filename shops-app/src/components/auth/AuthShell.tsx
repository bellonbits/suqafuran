import React, { useRef } from 'react';
import { ArrowLeft, Loader2, RotateCw } from 'lucide-react';

export function GoogleLogo({ className = 'w-5 h-5' }: { className?: string }) {
    return (
        <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
            <path
                fill="#4285F4"
                d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
            />
            <path
                fill="#34A853"
                d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
            />
            <path
                fill="#FBBC05"
                d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
            />
            <path
                fill="#EA4335"
                d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
            />
        </svg>
    );
}

interface AuthShellProps {
    title: string;
    subtitle: string;
    onBack: () => void;
    children: React.ReactNode;
}

export function AuthShell({ title, subtitle, onBack, children }: AuthShellProps) {
    return (
        <div className="min-h-[calc(100dvh-3rem)] md:min-h-[calc(100vh-5rem)] bg-white md:bg-slate-50 dark:bg-black flex flex-col md:items-center md:justify-center md:py-10 md:px-6">
            <div className="w-full md:max-w-3xl lg:max-w-4xl bg-white dark:bg-neutral-950 md:rounded-[32px] md:shadow-2xl md:border md:border-slate-200/70 dark:md:border-neutral-800 overflow-hidden flex-1 md:flex-initial flex flex-col md:grid md:grid-cols-12">
                {/* Branded Suqafuran Hero Header (Top banner on mobile, Left split panel on tablet/desktop) */}
                <div className="relative md:col-span-5 bg-gradient-to-br from-[#eef7ff] via-[#e2f1ff] to-[#fff7ed] dark:from-neutral-900 dark:via-neutral-900 dark:to-neutral-950 px-5 pt-5 pb-14 md:p-8 lg:p-10 text-center md:text-left text-slate-900 dark:text-white overflow-hidden flex flex-col justify-between border-b md:border-b-0 md:border-r border-sky-100 dark:border-neutral-800">
                    <div
                        aria-hidden="true"
                        className="absolute -top-10 -right-10 w-40 h-40 rounded-full bg-[#0078E8]/10 blur-xl pointer-events-none"
                    />
                    <div
                        aria-hidden="true"
                        className="absolute -bottom-12 -left-10 w-36 h-36 rounded-full bg-[#FF9600]/15 blur-xl pointer-events-none"
                    />

                    <div className="relative flex items-center justify-between md:justify-start md:gap-3 mb-4 md:mb-8">
                        <button
                            type="button"
                            onClick={onBack}
                            className="w-9 h-9 rounded-full bg-white/80 hover:bg-white dark:bg-neutral-800 dark:hover:bg-neutral-700 border border-slate-200/80 dark:border-neutral-700 flex items-center justify-center text-slate-700 dark:text-neutral-200 transition-colors shrink-0 shadow-xs"
                            aria-label="Go back"
                        >
                            <ArrowLeft className="w-4 h-4" />
                        </button>
                        <img
                            src="/icon1.png"
                            alt="Suqafuran"
                            className="h-8 sm:h-9 w-auto object-contain"
                        />
                        <div className="w-9 h-9 md:hidden" aria-hidden="true" />
                    </div>

                    <div className="relative md:my-auto">
                        <h1 className="text-2xl sm:text-[26px] lg:text-3xl font-black tracking-tight text-slate-900 dark:text-white">
                            {title}
                        </h1>
                        <p className="text-xs sm:text-sm text-slate-600 dark:text-neutral-300 mt-1.5 font-medium max-w-xs mx-auto md:mx-0 leading-relaxed">
                            {subtitle}
                        </p>

                        <ul className="hidden md:flex flex-col gap-2.5 mt-8 text-xs font-semibold text-slate-700 dark:text-neutral-300">
                            <li className="flex items-center gap-2">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#FF9600]" />
                                Verified local shops across Kenya
                            </li>
                            <li className="flex items-center gap-2">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#FF9600]" />
                                Instant buyer &amp; seller chat
                            </li>
                            <li className="flex items-center gap-2">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#FF9600]" />
                                Safe direct deals &amp; order tracking
                            </li>
                        </ul>
                    </div>

                    <p className="hidden md:block relative text-[11px] text-slate-400 dark:text-neutral-500 font-medium pt-6">
                        Suqafuran Marketplace
                    </p>
                </div>

                {/* Form Panel (Overlapping card on mobile, Right column on tablet/desktop) */}
                <div className="relative md:col-span-7 -mt-7 md:mt-0 rounded-t-[28px] md:rounded-none bg-white dark:bg-neutral-950 px-5 sm:px-8 lg:px-10 pt-6 pb-8 md:py-9 flex-1 flex flex-col justify-center">
                    <div className="w-full max-w-md mx-auto">
                        {children}
                    </div>
                </div>
            </div>
        </div>
    );
}

interface OtpCodeInputProps {
    value: string;
    onChange: (next: string) => void;
    length?: number;
    disabled?: boolean;
}

export function OtpCodeInput({ value, onChange, length = 6, disabled = false }: OtpCodeInputProps) {
    const inputsRef = useRef<Array<HTMLInputElement | null>>([]);
    const digits = Array.from({ length }, (_, idx) => value[idx] || '');

    const focusAt = (idx: number) => {
        const target = inputsRef.current[Math.max(0, Math.min(length - 1, idx))];
        target?.focus();
        target?.select();
    };

    const handleDigitChange = (idx: number, raw: string) => {
        const cleaned = raw.replace(/\D/g, '');
        if (!cleaned) {
            const next = digits.map((d, i) => (i === idx ? '' : d)).join('');
            onChange(next);
            return;
        }
        if (cleaned.length > 1) {
            const next = cleaned.slice(0, length);
            onChange(next);
            focusAt(Math.min(next.length, length - 1));
            return;
        }
        const arr = [...digits];
        arr[idx] = cleaned;
        onChange(arr.join(''));
        if (idx < length - 1) {
            focusAt(idx + 1);
        }
    };

    const handleKeyDown = (idx: number, e: React.KeyboardEvent<HTMLInputElement>) => {
        if (e.key === 'Backspace' && !digits[idx] && idx > 0) {
            const arr = [...digits];
            arr[idx - 1] = '';
            onChange(arr.join(''));
            focusAt(idx - 1);
        } else if (e.key === 'ArrowLeft' && idx > 0) {
            focusAt(idx - 1);
        } else if (e.key === 'ArrowRight' && idx < length - 1) {
            focusAt(idx + 1);
        }
    };

    const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
        const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, length);
        if (!pasted) return;
        e.preventDefault();
        onChange(pasted);
        focusAt(Math.min(pasted.length, length - 1));
    };

    return (
        <div className="flex items-center justify-center gap-2 sm:gap-2.5">
            {digits.map((digit, idx) => (
                <input
                    key={idx}
                    ref={(el) => {
                        inputsRef.current[idx] = el;
                    }}
                    type="text"
                    inputMode="numeric"
                    autoComplete={idx === 0 ? 'one-time-code' : 'off'}
                    maxLength={length}
                    disabled={disabled}
                    autoFocus={idx === 0}
                    value={digit}
                    aria-label={`Verification digit ${idx + 1}`}
                    onChange={(e) => handleDigitChange(idx, e.target.value)}
                    onKeyDown={(e) => handleKeyDown(idx, e)}
                    onPaste={handlePaste}
                    className="w-10 h-12 sm:w-12 sm:h-14 rounded-xl bg-slate-100 dark:bg-neutral-900 border border-slate-200/80 dark:border-neutral-800 text-center text-lg font-black text-gray-900 dark:text-white outline-none focus:ring-2 focus:ring-[#0078E8] focus:bg-white dark:focus:bg-neutral-950 transition-all"
                />
            ))}
        </div>
    );
}

interface OtpVerifyScreenProps {
    target: string;
    code: string;
    onChangeCode: (next: string) => void;
    onSubmit: (e: React.FormEvent) => void;
    onBack: () => void;
    onResend: () => void;
    cooldown: number;
    loading: boolean;
    error?: string;
    submitLabel?: string;
}

export function OtpVerifyScreen({
    target,
    code,
    onChangeCode,
    onSubmit,
    onBack,
    onResend,
    cooldown,
    loading,
    error,
    submitLabel = 'Verify',
}: OtpVerifyScreenProps) {
    return (
        <div className="min-h-[calc(100dvh-3rem)] md:min-h-[calc(100vh-5rem)] bg-white md:bg-slate-50 dark:bg-black flex flex-col md:items-center md:justify-center md:py-10 md:px-6">
            <div className="w-full md:max-w-lg bg-white dark:bg-neutral-950 md:rounded-[32px] md:shadow-2xl md:border md:border-slate-200/70 dark:md:border-neutral-800 px-6 py-7 sm:p-10 flex-1 md:flex-initial flex flex-col">
                <div className="flex items-center justify-between mb-8">
                    <button
                        type="button"
                        onClick={onBack}
                        className="w-10 h-10 rounded-full border border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 flex items-center justify-center text-gray-700 dark:text-neutral-200 hover:bg-slate-50 dark:hover:bg-neutral-800 transition-colors shadow-xs"
                        aria-label="Back"
                    >
                        <ArrowLeft className="w-4 h-4" />
                    </button>
                    <img src="/icon1.png" alt="Suqafuran" className="h-7 w-auto object-contain" />
                    <div className="w-10 h-10" aria-hidden="true" />
                </div>

                <div className="text-center space-y-2 mb-7">
                    <h1 className="text-2xl font-black text-gray-900 dark:text-white tracking-tight">
                        Verify Code
                    </h1>
                    <p className="text-xs sm:text-sm text-gray-500 dark:text-neutral-400">
                        Enter the verification code we sent to{' '}
                        <span className="font-bold text-[#0078E8] dark:text-sky-400 break-all">{target}</span>
                    </p>
                </div>

                {error && (
                    <div className="mb-5 p-3.5 rounded-2xl bg-red-50 dark:bg-red-950/30 border border-red-200/80 dark:border-red-900/50 text-red-600 dark:text-red-400 text-xs font-bold text-center">
                        {error}
                    </div>
                )}

                <form onSubmit={onSubmit} className="space-y-6">
                    <OtpCodeInput value={code} onChange={onChangeCode} length={6} disabled={loading} />

                    <div className="text-center space-y-1">
                        <p className="text-xs text-gray-500 dark:text-neutral-400">Didn't receive OTP?</p>
                        <button
                            type="button"
                            onClick={onResend}
                            disabled={cooldown > 0 || loading}
                            className="inline-flex items-center gap-1 text-xs font-bold text-[#0078E8] dark:text-sky-400 hover:underline disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                            {cooldown > 0 ? (
                                `Resend code in ${cooldown}s`
                            ) : (
                                <>
                                    <RotateCw className="w-3 h-3" /> Resend code
                                </>
                            )}
                        </button>
                    </div>

                    <button
                        type="submit"
                        disabled={loading || code.trim().length < 4}
                        className="w-full py-3.5 rounded-full bg-[#0078E8] hover:bg-[#0284c7] text-white font-bold text-sm shadow-md shadow-sky-500/20 transition-all active:scale-[0.99] disabled:opacity-50 flex items-center justify-center gap-2"
                    >
                        {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : submitLabel}
                    </button>
                </form>
            </div>
        </div>
    );
}
