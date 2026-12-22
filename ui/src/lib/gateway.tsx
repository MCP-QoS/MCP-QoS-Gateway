import { createContext, useContext } from 'react'
import { Health } from './api'

export interface GatewayStatus {
  online: boolean
  loading: boolean
  error: string | null
  health: Health | null
  version: string | null
  lastUpdated: number | null
  retry: () => void
}

export const GatewayContext = createContext<GatewayStatus>({
  online: true,
  loading: true,
  error: null,
  health: null,
  version: null,
  lastUpdated: null,
  retry: () => {},
})

export function useGateway(): GatewayStatus {
  return useContext(GatewayContext)
}
