import { useEffect, useState, useRef, useCallback } from 'react';
import { io, Socket } from 'socket.io-client';
import type { DashboardSnapshot } from '../types';

const SOCKET_URL = window.location.origin;

let _socket: Socket | null = null;

function getSocket(): Socket {
  if (!_socket) {
    _socket = io(SOCKET_URL, {
      transports: ['websocket', 'polling'],
      reconnection: true,
      reconnectionDelay: 1000,
      reconnectionAttempts: Infinity,
    });
  }
  return _socket;
}

export function useSocket() {
  const [connected, setConnected] = useState(false);
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null);
  const [lastUpdate, setLastUpdate] = useState<number>(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    const socket = getSocket();

    const onConnect = () => { if (mounted.current) setConnected(true); };
    const onDisconnect = () => { if (mounted.current) setConnected(false); };
    const onUpdate = (data: DashboardSnapshot) => {
      if (mounted.current) {
        setSnapshot(data);
        setLastUpdate(Date.now());
      }
    };

    if (socket.connected) {
      setConnected(true);
    }

    socket.on('connect', onConnect);
    socket.on('disconnect', onDisconnect);
    socket.on('dashboard_update', onUpdate);

    return () => {
      mounted.current = false;
      socket.off('connect', onConnect);
      socket.off('disconnect', onDisconnect);
      socket.off('dashboard_update', onUpdate);
    };
  }, []);

  return { connected, snapshot, lastUpdate };
}

export function useSocketEvent<T>(event: string, initial: T): T {
  const [value, setValue] = useState<T>(initial);

  useEffect(() => {
    const socket = getSocket();
    const handler = (data: T) => setValue(data);
    socket.on(event, handler);
    return () => { socket.off(event, handler); };
  }, [event]);

  return value;
}
