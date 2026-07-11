import { useEffect, useRef, useState } from "react";
import { WS_BASE_URL } from "../api";

export interface AuditEvent {
  event_id: string;
  timestamp: string;
  agent_id: string;
  agent_type: string;
  action_type: string;
  decision: string;
  severity: string;
  policy_matched?: string;
  latency_ms: number;
}

const MAX_EVENTS = 50;
const RECONNECT_BASE_MS = 1000;
const RECONNECT_MAX_MS = 30_000;

export function useWebSocket() {
  const [connected, setConnected] = useState(false);
  const [recentEvents, setRecentEvents] = useState<AuditEvent[]>([]);
  const attemptsRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let cancelled = false;

    function connect() {
      if (cancelled) return;
      const ws = new WebSocket(`${WS_BASE_URL}/ws/events`);
      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled) { ws.close(); return; }
        setConnected(true);
        attemptsRef.current = 0;
      };

      ws.onmessage = (msg) => {
        if (cancelled) return;
        try {
          const raw = JSON.parse(msg.data);
          if (raw?.error) return;
          const event = raw as AuditEvent;
          setRecentEvents((prev) => [event, ...prev].slice(0, MAX_EVENTS));
        } catch {
          // ignore malformed messages
        }
      };

      ws.onclose = () => {
        if (cancelled) return;
        setConnected(false);
        scheduleReconnect();
      };

      ws.onerror = () => {
        ws.close();
      };
    }

    function scheduleReconnect() {
      const delay = Math.min(
        RECONNECT_BASE_MS * 2 ** attemptsRef.current,
        RECONNECT_MAX_MS,
      );
      attemptsRef.current += 1;
      timerRef.current = setTimeout(connect, delay);
    }

    connect();

    return () => {
      cancelled = true;
      if (timerRef.current) clearTimeout(timerRef.current);
      wsRef.current?.close();
    };
  }, []);

  return { connected, recentEvents };
}
