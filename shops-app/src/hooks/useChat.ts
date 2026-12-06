import { useEffect, useRef, useState, useCallback } from 'react';
import type { ChatMessage } from '@/types';
import { API_BASE_URL } from '@/services/api';
import { useRealtimeStore } from '@/store/useRealtime';

export type { ChatMessage };

interface ChatUser {
  id: number;
  name: string;
  avatar?: string;
  is_online: boolean;
  is_typing: boolean;
  is_recording?: boolean;
}

interface UseChatReturn {
  isConnected: boolean;
  userStatus: ChatUser | null;
  sendMessage: (content: string, receiverId: number, listingId?: number) => void;
  setTyping: (receiverId: number, isTyping: boolean) => void;
  setRecording: (receiverId: number, isRecording: boolean) => void;
  sendReaction: (messageId: number, emoji: string, otherUserId: number) => void;
  subscribeToUser: (userId: number) => void;
  onMessage: (callback: (message: ChatMessage) => void) => void;
  onReaction: (callback: (data: any) => void) => void;
}

export function useChat(token: string): UseChatReturn {
  const wsRef = useRef<WebSocket | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const [userStatus, setUserStatus] = useState<ChatUser | null>(null);
  const typingTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const recordingTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const pingTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const messageCallbackRef = useRef<((message: ChatMessage) => void) | null>(null);
  const reactionCallbackRef = useRef<((data: any) => void) | null>(null);
  const presencePollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const subscribedUserIdRef = useRef<number | null>(null);
  const lastRealtimeEvent = useRealtimeStore((s) => s.lastEvent);
  const realtimeConnected = useRealtimeStore((s) => s.isConnected);

  const getWsUrl = useCallback(() => {
    const wsBase = API_BASE_URL.replace(/^https:/, 'wss:').replace(/^http:/, 'ws:');
    return `${wsBase}/ws/chat?token=${encodeURIComponent(token)}`;
  }, [token]);

  // Connect to WebSocket with keepalive pings; degrade silently if blocked
  useEffect(() => {
    if (!token) return;

    const wsUrl = getWsUrl();

    try {
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        setIsConnected(true);
        if (subscribedUserIdRef.current && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ event_type: 'subscribe', other_user_id: subscribedUserIdRef.current }));
        }
        if (pingTimerRef.current) clearInterval(pingTimerRef.current);
        pingTimerRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            try {
              ws.send(JSON.stringify({ event_type: 'ping' }));
            } catch {
              // ignore
            }
          }
        }, 30000);
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (!data) return;

          if (data.event_type === 'ping') {
            if (ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ event_type: 'pong' }));
            }
            return;
          }

          if (data.event_type === 'new_message') {
            const rawContent = data.content ?? '';
            const message: ChatMessage = {
              id: data.id || Date.now(),
              sender_id: data.sender_id,
              receiver_id: data.receiver_id,
              content: typeof rawContent === 'string' ? rawContent : String(rawContent ?? ''),
              listing_id: data.listing_id,
              timestamp: data.timestamp || new Date().toISOString(),
              created_at: data.timestamp || new Date().toISOString(),
            };
            if (messageCallbackRef.current) {
              messageCallbackRef.current(message);
            }
          } else if (data.event_type === 'user_typing') {
            setUserStatus(prev => ({
              ...prev,
              id: data.user_id,
              is_typing: true,
              is_recording: false,
            } as ChatUser));

            if (typingTimeoutRef.current) {
              clearTimeout(typingTimeoutRef.current);
            }
            typingTimeoutRef.current = setTimeout(() => {
              setUserStatus(prev => ({
                ...prev,
                id: data.user_id,
                is_typing: false,
              } as ChatUser));
            }, 2500);
          } else if (data.event_type === 'user_stopped_typing') {
            setUserStatus(prev => ({
              ...prev,
              id: data.user_id,
              is_typing: false,
            } as ChatUser));
          } else if (data.event_type === 'user_recording') {
            setUserStatus(prev => ({
              ...prev,
              id: data.user_id,
              is_recording: true,
              is_typing: false,
            } as ChatUser));

            if (recordingTimeoutRef.current) {
              clearTimeout(recordingTimeoutRef.current);
            }
            recordingTimeoutRef.current = setTimeout(() => {
              setUserStatus(prev => ({
                ...prev,
                id: data.user_id,
                is_recording: false,
              } as ChatUser));
            }, 8000);
          } else if (data.event_type === 'user_stopped_recording') {
            setUserStatus(prev => ({
              ...prev,
              id: data.user_id,
              is_recording: false,
            } as ChatUser));
          } else if (data.event_type === 'presence') {
            setUserStatus(prev => ({
              ...prev,
              id: data.user_id,
              is_online: data.status === 'online',
            } as ChatUser));
          } else if (data.event_type === 'reaction') {
            if (reactionCallbackRef.current) {
              reactionCallbackRef.current(data);
            }
          }
        } catch {
          // Ignore invalid frames
        }
      };

      ws.onerror = () => {
        setIsConnected(false);
      };

      ws.onclose = () => {
        setIsConnected(false);
        if (pingTimerRef.current) {
          clearInterval(pingTimerRef.current);
          pingTimerRef.current = null;
        }
      };

      return () => {
        ws.close();
        if (pingTimerRef.current) {
          clearInterval(pingTimerRef.current);
          pingTimerRef.current = null;
        }
        if (typingTimeoutRef.current) {
          clearTimeout(typingTimeoutRef.current);
        }
        if (recordingTimeoutRef.current) {
          clearTimeout(recordingTimeoutRef.current);
        }
        if (presencePollTimerRef.current) {
          clearInterval(presencePollTimerRef.current);
          presencePollTimerRef.current = null;
        }
      };
    } catch {
      setIsConnected(false);
    }
  }, [token, getWsUrl]);

  // Forward real-time message events arriving over Notification SSE/WS when direct chat WS is offline
  useEffect(() => {
    if (!lastRealtimeEvent || lastRealtimeEvent.type !== 'message') return;
    const payload = lastRealtimeEvent.payload || {};
    const senderId = Number(payload.sender_id);
    if (!senderId || !messageCallbackRef.current) return;
    const rawContent = payload.content ?? payload.message ?? '';
    const msgIdRaw = String(payload.id || '').replace(/^msg_/, '');
    const parsedId = Number(msgIdRaw);
    messageCallbackRef.current({
      id: Number.isFinite(parsedId) && parsedId > 0 ? parsedId : Date.now(),
      sender_id: senderId,
      receiver_id: Number(payload.receiver_id || 0),
      content: typeof rawContent === 'string' ? rawContent : String(rawContent ?? ''),
      listing_id: payload.listing_id ? Number(payload.listing_id) : undefined,
      timestamp: lastRealtimeEvent.timestamp || new Date().toISOString(),
      created_at: lastRealtimeEvent.timestamp || new Date().toISOString(),
    });
  }, [lastRealtimeEvent]);

  const checkPresence = useCallback(async (userId: number) => {
    if (!token || !userId) return;
    try {
      const res = await fetch(`${API_BASE_URL}/messages/users/${userId}/presence`, {
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: 'application/json',
        },
      });
      if (res.ok) {
        const data = await res.json();
        setUserStatus(prev => ({
          id: userId,
          name: prev?.id === userId ? prev.name : '',
          avatar: prev?.id === userId ? prev.avatar : undefined,
          is_online: Boolean(data.is_online),
          is_typing: prev?.id === userId ? prev.is_typing : false,
        }));
      }
    } catch {
      // Ignore network errors
    }
  }, [token]);

  const sendMessage = useCallback(
    async (content: string, receiverId: number, listingId?: number) => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(
          JSON.stringify({
            event_type: 'message',
            other_user_id: receiverId,
            content,
            listing_id: listingId,
          })
        );
        return;
      }

      // HTTP fallback when WebSocket is unavailable or blocked
      try {
        await fetch(`${API_BASE_URL}/messages/`, {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${token}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            receiver_id: receiverId,
            content,
            listing_id: listingId,
          }),
        });
      } catch (err) {
        console.error('[Chat] Failed to send message:', err);
      }
    },
    [token]
  );

  const setTyping = useCallback((receiverId: number, isTyping: boolean) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }

    wsRef.current.send(
      JSON.stringify({
        event_type: isTyping ? 'typing' : 'stop_typing',
        other_user_id: receiverId,
      })
    );
  }, []);

  const setRecording = useCallback((receiverId: number, isRecording: boolean) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }

    wsRef.current.send(
      JSON.stringify({
        event_type: isRecording ? 'recording' : 'stop_recording',
        other_user_id: receiverId,
      })
    );
  }, []);

  const subscribeToUser = useCallback((userId: number) => {
    subscribedUserIdRef.current = userId;

    // 1. Immediate presence check via HTTP
    checkPresence(userId);

    // 2. Poll presence every 10 seconds to keep online status accurate
    if (presencePollTimerRef.current) {
      clearInterval(presencePollTimerRef.current);
    }
    presencePollTimerRef.current = setInterval(() => {
      if (subscribedUserIdRef.current === userId) {
        checkPresence(userId);
      }
    }, 10000);

    // 3. If WebSocket is connected, also send subscribe frame
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          event_type: 'subscribe',
          other_user_id: userId,
        })
      );
    }
  }, [checkPresence]);

  const onMessage = useCallback((callback: (message: ChatMessage) => void) => {
    messageCallbackRef.current = callback;
  }, []);

  const onReaction = useCallback((callback: (data: any) => void) => {
    reactionCallbackRef.current = callback;
  }, []);

  const sendReaction = useCallback((messageId: number, emoji: string, otherUserId: number) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          event_type: 'reaction',
          message_id: messageId,
          emoji,
          other_user_id: otherUserId,
        })
      );
    }
  }, []);

  return {
    isConnected: isConnected || realtimeConnected,
    userStatus,
    sendMessage,
    setTyping,
    setRecording,
    sendReaction,
    subscribeToUser,
    onMessage,
    onReaction,
  };
}
