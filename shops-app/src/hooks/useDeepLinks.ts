import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Capacitor } from '@capacitor/core';
import { App, type URLOpenListenerEvent } from '@capacitor/app';
import { parseDeepLink } from '@/services/deepLink';

/**
 * Listens for App Links / Universal Links / custom-scheme URLs and routes the
 * webview to the matching in-app path. Handles both warm (app already running)
 * and cold-start (getLaunchUrl) cases.
 */
export function useDeepLinks() {
    const navigate = useNavigate();
    const lastUrl = useRef<string | null>(null);

    useEffect(() => {
        if (!Capacitor.isNativePlatform()) return;

        let disposed = false;

        const handleUrl = (rawUrl: string | null | undefined) => {
            if (!rawUrl || rawUrl === lastUrl.current) return;
            lastUrl.current = rawUrl;
            const path = parseDeepLink(rawUrl);
            if (path) navigate(path, { replace: false });
        };

        const listeners: Array<{ remove: () => Promise<void> }> = [];

        App.addListener('appUrlOpen', (event: URLOpenListenerEvent) => {
            handleUrl(event.url);
        }).then((listener) => {
            if (disposed) listener.remove();
            else listeners.push(listener);
        });

        App.getLaunchUrl()
            .then((result) => {
                if (!disposed) handleUrl(result?.url);
            })
            .catch(() => {
                // No launch URL on a normal cold start.
            });

        return () => {
            disposed = true;
            listeners.forEach((listener) => listener.remove().catch(() => undefined));
        };
    }, [navigate]);
}

export default useDeepLinks;
