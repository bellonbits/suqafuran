"use client";

import { useEffect, useRef } from 'react';
import { useAuthStore } from '../../store/useAuth';
import { useRealtimeStore } from '../../store/useRealtime';
import { API_BASE_URL } from '../../services/api';
import { playNotificationSound, requestPushPermission, showPushNotification } from '../../utils/notificationAudioAndPush';

const INITIAL_RECONNECT_DELAY_MS = 1500;
const MAX_RECONNECT_DELAY_MS = 30000;
const MAX_WS_RECONNECT_ATTEMPTS = 5;
const PING_INTERVAL_MS = 30000;
const CONNECTION_TIMEOUT_MS = 10000;

function buildSocketUrl(token: string): string {
    try {
        const wsBase = API_BASE_URL.replace(/^https:/, 'wss:').replace(/^http:/, 'ws:');
        return `${wsBase}/notifications/ws?token=${encodeURIComponent(token)}`;
    } catch {
        return '';
    }
}

function buildSseUrl(token: string): string {
    try {
        return `${API_BASE_URL}/notifications/sse?token=${encodeURIComponent(token)}`;
    } catch {
        return '';
    }
}

/**
 * Mounted once at the app root. Maintains a real-time channel to
 * wss://app.suqafuran.com/api/v1/notifications/ws and automatically falls
 * back to Server-Sent Events (/api/v1/notifications/sse) over standard HTTPS
 * if WebSocket upgrades are blocked by proxies or network policies.
 */
export function RealtimeConnection() {
    const token = useAuthStore((s) => s.token);
    const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
    const socketRef = useRef<WebSocket | null>(null);
    const eventSourceRef = useRef<EventSource | null>(null);
    const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
    const pingTimer = useRef<ReturnType<typeof setInterval> | null>(null);
    const connectionTimeoutTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
    const reconnectAttempt = useRef(0);
    const hasOpenedWsOnce = useRef(false);
    const processedEventIds = useRef<Set<string>>(new Set());

    useEffect(() => {
        if (!isAuthenticated || !token) {
            if (socketRef.current) {
                socketRef.current.close(1000, "User logged out");
                socketRef.current = null;
            }
            if (eventSourceRef.current) {
                eventSourceRef.current.close();
                eventSourceRef.current = null;
            }
            if (reconnectTimer.current) {
                clearTimeout(reconnectTimer.current);
                reconnectTimer.current = null;
            }
            if (pingTimer.current) {
                clearInterval(pingTimer.current);
                pingTimer.current = null;
            }
            if (connectionTimeoutTimer.current) {
                clearTimeout(connectionTimeoutTimer.current);
                connectionTimeoutTimer.current = null;
            }
            reconnectAttempt.current = 0;
            hasOpenedWsOnce.current = false;
            useRealtimeStore.getState().setConnected(false);
            return;
        }

        let cancelled = false;
        requestPushPermission().catch(() => {});

        function handleIncomingEvent(data: any) {
            if (!data || cancelled) return;
            if (data.type === 'pong' || data.type === 'connection') return;
            if (data.error && String(data.error).includes('Unauthorized')) {
                console.warn('[Realtime] Server reported unauthorized token');
                return;
            }

            const eventPayload = (data.payload || data) as Record<string, unknown>;
            const eventType = String(data.type || 'notification');
            const eventId = String(
                data.id ||
                eventPayload.id ||
                `${eventType}-${eventPayload.created_at || Date.now()}`
            );

            if (processedEventIds.current.has(eventId)) return;
            processedEventIds.current.add(eventId);
            if (processedEventIds.current.size > 200) {
                const firstItem = processedEventIds.current.values().next().value;
                if (firstItem) processedEventIds.current.delete(firstItem);
            }

            const title = (eventPayload.title as string) || eventType.replace(/_/g, ' ').toUpperCase();
            const message =
                (eventPayload.message as string) ||
                (eventPayload.content as string) ||
                'New notification on Suqafuran';

            playNotificationSound();
            showPushNotification(title, message);

            useRealtimeStore.getState().pushEvent({
                type: eventType,
                payload: eventPayload,
                timestamp: String(data.timestamp || eventPayload.created_at || new Date().toISOString()),
            });
        }

        async function fetchInitialNotifications() {
            try {
                const res = await fetch(`${API_BASE_URL}/notifications/?unread_only=true`, {
                    headers: {
                        Authorization: `Bearer ${token}`,
                        Accept: 'application/json',
                    },
                });
                if (!res.ok) return;
                const data = await res.json();
                if (Array.isArray(data) && !cancelled) {
                    const formattedEvents = data.map((item: any) => {
                        const eventId = String(item.id || item._id || `${item.type}-${item.created_at}`);
                        processedEventIds.current.add(eventId);
                        const rawData = typeof item.data === 'object' && item.data ? item.data : {};
                        return {
                            type: item.type || 'notification',
                            payload: {
                                ...rawData,
                                id: item.id,
                                is_read: item.is_read,
                                created_at: item.created_at,
                            },
                            timestamp: item.created_at || new Date().toISOString(),
                        };
                    });
                    useRealtimeStore.getState().setEvents(formattedEvents);
                }
            } catch {
                // Ignore transient network errors on initial fetch
            }
        }

        fetchInitialNotifications();

        function connectSseFallback() {
            if (cancelled || !token || !isAuthenticated || typeof EventSource === 'undefined') return;
            if (eventSourceRef.current) return;

            const sseUrl = buildSseUrl(token);
            if (!sseUrl) return;

            console.log('[Realtime] Switching to HTTPS Server-Sent Events (/notifications/sse)');
            const es = new EventSource(sseUrl);
            eventSourceRef.current = es;

            es.addEventListener('connection', () => {
                if (!cancelled) {
                    console.log('[Realtime] SSE connected successfully');
                    useRealtimeStore.getState().setConnected(true);
                }
            });

            es.addEventListener('notification', (ev: MessageEvent) => {
                try {
                    handleIncomingEvent(JSON.parse(ev.data));
                } catch {
                    // Ignore malformed SSE event
                }
            });

            es.onmessage = (ev: MessageEvent) => {
                try {
                    handleIncomingEvent(JSON.parse(ev.data));
                } catch {
                    // Ignore heartbeat or malformed data
                }
            };

            es.onerror = () => {
                if (!cancelled && es.readyState === EventSource.CLOSED) {
                    useRealtimeStore.getState().setConnected(false);
                }
            };
        }

        function connect() {
            if (cancelled || !token || !isAuthenticated) return;

            try {
                const socketUrl = buildSocketUrl(token);
                if (!socketUrl) {
                    connectSseFallback();
                    return;
                }

                const sanitizedUrl = socketUrl.replace(/token=[^&]*/, 'token=***');
                console.log(`[WebSocket] Connecting to ${sanitizedUrl}`);

                const ws = new WebSocket(socketUrl);
                socketRef.current = ws;

                connectionTimeoutTimer.current = setTimeout(() => {
                    if (ws.readyState === WebSocket.CONNECTING) {
                        console.warn('[WebSocket] Handshake timed out, falling back');
                        ws.close();
                    }
                }, CONNECTION_TIMEOUT_MS);

                ws.onopen = () => {
                    if (connectionTimeoutTimer.current) {
                        clearTimeout(connectionTimeoutTimer.current);
                        connectionTimeoutTimer.current = null;
                    }
                    hasOpenedWsOnce.current = true;
                    reconnectAttempt.current = 0;
                    console.log('[WebSocket] Connected successfully');
                    useRealtimeStore.getState().setConnected(true);

                    if (pingTimer.current) clearInterval(pingTimer.current);
                    pingTimer.current = setInterval(() => {
                        if (ws.readyState === WebSocket.OPEN) {
                            try {
                                ws.send(JSON.stringify({ type: 'ping' }));
                            } catch {
                                // Ignore send errors
                            }
                        }
                    }, PING_INTERVAL_MS);
                };

                ws.onmessage = (event) => {
                    try {
                        const data = JSON.parse(event.data);
                        if (!data) return;
                        if (data.type === 'ping') {
                            if (ws.readyState === WebSocket.OPEN) {
                                ws.send(JSON.stringify({ type: 'pong' }));
                            }
                            return;
                        }
                        handleIncomingEvent(data);
                    } catch {
                        // Ignore non-json frames
                    }
                };

                ws.onclose = (event) => {
                    if (connectionTimeoutTimer.current) {
                        clearTimeout(connectionTimeoutTimer.current);
                        connectionTimeoutTimer.current = null;
                    }
                    if (pingTimer.current) {
                        clearInterval(pingTimer.current);
                        pingTimer.current = null;
                    }

                    useRealtimeStore.getState().setConnected(false);
                    if (cancelled) return;

                    if (event.code === 1008 || event.code === 4401) {
                        console.warn('[WebSocket] Authentication rejected by server. Stopping reconnection.');
                        return;
                    }

                    // If WebSocket upgrade is blocked (1006 before ever opening), switch straight to HTTPS SSE
                    if (!hasOpenedWsOnce.current && event.code === 1006) {
                        connectSseFallback();
                        return;
                    }

                    if (reconnectAttempt.current < MAX_WS_RECONNECT_ATTEMPTS) {
                        const baseDelay = Math.min(
                            INITIAL_RECONNECT_DELAY_MS * Math.pow(1.5, reconnectAttempt.current),
                            MAX_RECONNECT_DELAY_MS
                        );
                        const delay = baseDelay + Math.floor(Math.random() * 500);
                        reconnectAttempt.current++;
                        reconnectTimer.current = setTimeout(connect, delay);
                    } else {
                        connectSseFallback();
                    }
                };

                ws.onerror = () => {
                    if (connectionTimeoutTimer.current) {
                        clearTimeout(connectionTimeoutTimer.current);
                        connectionTimeoutTimer.current = null;
                    }
                };
            } catch {
                connectSseFallback();
            }
        }

        connect();

        return () => {
            cancelled = true;
            if (connectionTimeoutTimer.current) {
                clearTimeout(connectionTimeoutTimer.current);
                connectionTimeoutTimer.current = null;
            }
            if (reconnectTimer.current) {
                clearTimeout(reconnectTimer.current);
                reconnectTimer.current = null;
            }
            if (pingTimer.current) {
                clearInterval(pingTimer.current);
                pingTimer.current = null;
            }
            if (socketRef.current) {
                socketRef.current.close(1000, "Component unmounted");
                socketRef.current = null;
            }
            if (eventSourceRef.current) {
                eventSourceRef.current.close();
                eventSourceRef.current = null;
            }
            useRealtimeStore.getState().setConnected(false);
        };
    }, [isAuthenticated, token]);

    return null;
}
