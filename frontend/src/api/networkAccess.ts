import { api } from "./client";

export interface NetworkAccessState {
  /** False outside the installed desktop app, where nothing at start-up reads the setting. */
  can_change: boolean;
  enabled: boolean;
  /** What the running backend is doing; differs from `enabled` until a restart. */
  active: boolean;
  port: number;
  addresses: string[];
}

export const networkAccessApi = {
  get: () => api.get<NetworkAccessState>("/network-access"),
  setEnabled: (enabled: boolean) => api.put<NetworkAccessState>("/network-access", { enabled }),
  resetPassword: () => api.post<{ shared_password: string }>("/network-access/reset-password"),
};
