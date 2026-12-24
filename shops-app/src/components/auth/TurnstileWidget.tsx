import { useEffect, useRef } from 'react';
import { isCapacitorApp } from '@/lib/capacitor-utils';

declare global {
    interface Window {
        turnstile?: {
            render: (
                container: HTMLElement,
                options: {
                    sitekey: string;
                    action?: string;
                    theme?: 'light' | 'dark' | 'auto';
                    callback?: (token: string) => void;
                    'expired-callback'?: () => void;
                    'error-callback'?: () => void;
                }
            ) => string;
            reset: (widgetId?: string) => void;
            remove: (widgetId?: string) => void;
        };
    }
}

const TURNSTILE_SCRIPT_ID = 'cf-turnstile-script';
const TURNSTILE_SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';

interface TurnstileWidgetProps {
    action?: string;
    onVerify: (token: string) => void;
    onExpire?: () => void;
    resetKey?: number;
}

export function TurnstileWidget({ action, onVerify, onExpire, resetKey = 0 }: TurnstileWidgetProps) {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const widgetIdRef = useRef<string | null>(null);
    const onVerifyRef = useRef(onVerify);
    const onExpireRef = useRef(onExpire);

    onVerifyRef.current = onVerify;
    onExpireRef.current = onExpire;

    const siteKey = (import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined)?.trim();

    useEffect(() => {
        if (!siteKey || isCapacitorApp()) return;

        let cancelled = false;

        const mountWidget = () => {
            if (cancelled || !containerRef.current || !window.turnstile) return;
            if (widgetIdRef.current) {
                try {
                    window.turnstile.remove(widgetIdRef.current);
                } catch {
                    // Ignore cleanup errors
                }
                widgetIdRef.current = null;
            }
            widgetIdRef.current = window.turnstile.render(containerRef.current, {
                sitekey: siteKey,
                ...(action ? { action } : {}),
                theme: 'auto',
                callback: (token: string) => onVerifyRef.current(token),
                'expired-callback': () => onExpireRef.current?.(),
                'error-callback': () => onExpireRef.current?.(),
            });
        };

        if (window.turnstile) {
            mountWidget();
        } else {
            let script = document.getElementById(TURNSTILE_SCRIPT_ID) as HTMLScriptElement | null;
            if (!script) {
                script = document.createElement('script');
                script.id = TURNSTILE_SCRIPT_ID;
                script.src = TURNSTILE_SCRIPT_SRC;
                script.async = true;
                script.defer = true;
                document.head.appendChild(script);
            }
            script.addEventListener('load', mountWidget);
            return () => {
                cancelled = true;
                script?.removeEventListener('load', mountWidget);
            };
        }

        return () => {
            cancelled = true;
            if (widgetIdRef.current && window.turnstile) {
                try {
                    window.turnstile.remove(widgetIdRef.current);
                } catch {
                    // Ignore cleanup errors
                }
                widgetIdRef.current = null;
            }
        };
    }, [siteKey]);

    useEffect(() => {
        if (resetKey > 0 && widgetIdRef.current && window.turnstile) {
            try {
                window.turnstile.reset(widgetIdRef.current);
            } catch {
                // Ignore reset errors
            }
        }
    }, [resetKey]);

    if (!siteKey || isCapacitorApp()) return null;

    return <div ref={containerRef} className="flex justify-center my-2" />;
}
