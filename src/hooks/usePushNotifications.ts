import { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';

export interface PushEventDetail {
    title?: string;
    body?: string;
    category: string;
    path: string | null;
    state: 'foreground' | 'background' | 'terminated';
    raw: Record<string, unknown>;
}

export function usePushNotifications(): PushEventDetail | null {
    const [lastEvent, setLastEvent] = useState<PushEventDetail | null>(null);

    useEffect(() => {
        const handler = (event: Event) => {
            const detail = (event as CustomEvent<PushEventDetail>).detail;
            if (!detail) return;
            setLastEvent(detail);
            if (detail.state === 'foreground' && (detail.title || detail.body)) {
                const message = detail.title
                    ? `${detail.title}${detail.body ? ` — ${detail.body}` : ''}`
                    : detail.body || 'New notification';
                toast(message);
            }
        };

        window.addEventListener('suqafuran:push', handler as EventListener);
        return () => window.removeEventListener('suqafuran:push', handler as EventListener);
    }, []);

    return lastEvent;
}

export default usePushNotifications;
