import { getWsBaseUrl } from './backend';
import { useExperimentStore } from '../store/experimentStore';

let experimentSocket: WebSocket | null = null;

export function streamExperiment(name: string) {
  if (experimentSocket) {
    experimentSocket.close();
  }

  const url = `${getWsBaseUrl()}/ws/experiment/${name}`;
  experimentSocket = new WebSocket(url);
  const store = useExperimentStore.getState();

  store.startExperiment(name);

  experimentSocket.onmessage = (event) => {
    store.addLogLine(event.data);
    if (event.data.includes('[… finished, exit')) {
      store.endExperiment(event.data.includes('exit 0') ? 'completed' : 'failed');
    }
  };

  experimentSocket.onclose = () => {
    experimentSocket = null;
  };
}

export function disconnectExperiment() {
  if (experimentSocket) {
    experimentSocket.close();
    experimentSocket = null;
  }
}
