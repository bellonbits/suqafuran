import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Capacitor } from '@capacitor/core';
import { App as CapApp } from '@capacitor/app';
import { parseDeepLink } from '../services/deepLinkService';

export function useDeepLinks(): void {
    const navigate = useNavigate();

    useEffect(() => {
        if (!Capacitor.isNativePlatform()) return;

        let active = true;

        const handleUrl = (url?: string | null) => {
            if (!url || !active) return;
            const path = parseDeepLink(url);
            if (path) navigate(path);
        };

        const listener = CapApp.addListener('appUrlOpen', (event) => {
            handleUrl(event.url);
        });

        CapApp.getLaunchUrl()
            .then((result) => {
                if (result?.url) {
                    setTimeout(() => handleUrl(result.url), 300);
                }
            })
            .catch(() => undefined);

        return () => {
            active = false;
            listener.then((handle) => handle.remove()).catch(() => undefined);
        };
    }, [navigate]);
}

export default useDeepLinks;
