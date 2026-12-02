import { apiRequest, apiUrl } from "./client";

export type MembershipRole = "admin" | "reviewer" | "viewer";

export interface GoogleAuthConfig {
  enabled: boolean;
  client_id: string | null;
  login_url: string;
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  created_at: string;
}

export interface CompanyMembership {
  id: string;
  company_id: string;
  company_name: string;
  company_industry: string | null;
  role: MembershipRole;
  created_at: string;
}

export interface OtpRequestResponse {
  email: string;
  expires_in_minutes: number;
  delivery: string;
  dev_otp_code: string | null;
}

export interface AuthSessionResponse {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: AuthUser;
  memberships: CompanyMembership[];
}

export interface AuthMeResponse {
  user: AuthUser;
  memberships: CompanyMembership[];
}

export interface CompanyMember {
  user_id: string;
  email: string;
  full_name: string;
  role: MembershipRole;
  created_at: string;
}

export function requestOtp(email: string, fullName?: string): Promise<OtpRequestResponse> {
  return apiRequest<OtpRequestResponse>("/auth/request-otp", {
    method: "POST",
    body: JSON.stringify({
      email,
      ...(fullName?.trim() ? { full_name: fullName.trim() } : {}),
    }),
  });
}

export function verifyOtp(
  email: string,
  code: string,
  fullName?: string,
): Promise<AuthSessionResponse> {
  return apiRequest<AuthSessionResponse>("/auth/verify-otp", {
    method: "POST",
    body: JSON.stringify({
      email,
      code,
      ...(fullName?.trim() ? { full_name: fullName.trim() } : {}),
    }),
  });
}

export function getMe(): Promise<AuthMeResponse> {
  return apiRequest<AuthMeResponse>("/auth/me");
}

export function logout(): Promise<void> {
  return apiRequest<void>("/auth/logout", {
    method: "POST",
  });
}

export function listCompanyMembers(companyId: string): Promise<CompanyMember[]> {
  return apiRequest<CompanyMember[]>(`/companies/${companyId}/members`);
}

export function addCompanyMember(
  companyId: string,
  input: { email: string; full_name?: string; role: MembershipRole },
): Promise<CompanyMember> {
  return apiRequest<CompanyMember>(`/companies/${companyId}/members`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getGoogleAuthConfig(): Promise<GoogleAuthConfig> {
  return apiRequest<GoogleAuthConfig>("/auth/google/config");
}

export function getGoogleLoginUrl(): string {
  return apiUrl("/auth/google/login");
}

