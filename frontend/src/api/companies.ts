import { apiRequest } from "./client";

export interface Company {
  id: string;
  name: string;
  industry: string | null;
  registration_number: string | null;
  website: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreateCompanyInput {
  name: string;
  industry?: string;
}

export type UpdateCompanyInput = CreateCompanyInput & {
  registration_number?: string;
  website?: string;
};

export function listCompanies(): Promise<Company[]> {
  return apiRequest<Company[]>("/companies");
}

export function createCompany(input: CreateCompanyInput): Promise<Company> {
  return apiRequest<Company>("/companies", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function updateCompany(companyId: string, input: UpdateCompanyInput): Promise<Company> {
  return apiRequest<Company>(`/companies/${companyId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}
