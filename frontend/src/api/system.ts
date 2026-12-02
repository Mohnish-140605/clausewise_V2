import { apiRequest } from "./client";

export interface SystemModelsResponse {
  active_model: string;
  available_models: string[];
}

export function listSystemModels(): Promise<SystemModelsResponse> {
  return apiRequest<SystemModelsResponse>("/system/models");
}

export function setActiveSystemModel(model: string): Promise<SystemModelsResponse> {
  return apiRequest<SystemModelsResponse>("/system/models", {
    method: "PUT",
    body: JSON.stringify({ model }),
  });
}
