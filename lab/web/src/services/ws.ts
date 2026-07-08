import { getWsBaseUrl } from './backend';
import { useTelemetryStore } from '../store/telemetryStore';
import { Frame } from '../types';

let socket: WebSocket | null = null;
let reconnectTimer: any = null;

export function connectTelemetry() {
  if (socket) return;

  const url = `${getWsBaseUrl()}/ws/telemetry`;
  socket = new WebSocket(url);

  socket.onmessage = (event) => {
    try {
      const frame: Frame = JSON.parse(event.data);
      // setFrame handles backpressure internally by keeping only the latest frame 
      // in the store and maintaining bounded history buffers.
      useTelemetryStore.getState().setFrame(frame);
    } catch (e) {
      console.error('Failed to parse telemetry frame', e);
    }
  };

  socket.onclose = () => {
    socket = null;
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connectTelemetry, 2000); // auto-reconnect
  };

  socket.onerror = (err) => {
    console.error('Telemetry WebSocket Error:', err);
    socket?.close();
  };
}

export function disconnectTelemetry() {
  clearTimeout(reconnectTimer);
  if (socket) {
    socket.close();
    socket = null;
  }
}
