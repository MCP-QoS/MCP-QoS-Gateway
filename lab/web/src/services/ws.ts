import { getWsBaseUrl } from './backend';
import { useTelemetryStore } from '../store/telemetryStore';
import { Frame } from '../types';

let socket: WebSocket | null = null;
let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
let keepAlive: ReturnType<typeof setInterval> | null = null;
let backoff = 1000; // grows on repeated failure so a down backend doesn't spin the console

export function connectTelemetry() {
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  const url = `${getWsBaseUrl()}/ws/telemetry`;
  socket = new WebSocket(url);

  socket.onopen = () => {
    backoff = 1000;
    // Keepalive: the backend's receive loop treats any client message as a no-op ping.
    // This stops dev proxies / load balancers from idle-closing the socket.
    if (keepAlive) clearInterval(keepAlive);
    keepAlive = setInterval(() => {
      if (socket?.readyState === WebSocket.OPEN) socket.send('ping');
    }, 15000);
  };

  socket.onmessage = (event) => {
    try {
      const frame: Frame = JSON.parse(event.data);
      useTelemetryStore.getState().setFrame(frame); // store keeps only the latest + bounded history
    } catch {
      /* ignore malformed frame */
    }
  };

  const cleanupAndReconnect = () => {
    if (keepAlive) { clearInterval(keepAlive); keepAlive = null; }
    socket = null;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connectTelemetry, backoff);
    backoff = Math.min(backoff * 1.6, 10000);
  };

  socket.onclose = cleanupAndReconnect;
  socket.onerror = () => { socket?.close(); }; // close → onclose → reconnect (no console spam)
}

export function disconnectTelemetry() {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  if (keepAlive) { clearInterval(keepAlive); keepAlive = null; }
  if (socket) {
    socket.onclose = null; // don't reconnect on an intentional close
    socket.close();
    socket = null;
  }
}
