import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  getGoogleAuthConfig,
  getGoogleLoginUrl,
  requestOtp,
  verifyOtp,
} from "../../api/auth";
import type { AuthSessionResponse } from "../../api/auth";
import { setAuthToken } from "../../api/client";
import ClauseWiseLogo from "../../components/ClauseWiseLogo";

interface AuthScreenProps {
  initialError?: string | null;
  onAuthenticated: (session: AuthSessionResponse) => void;
}

export default function AuthScreen({
  initialError = null,
  onAuthenticated,
}: AuthScreenProps) {
  const [googleEnabled, setGoogleEnabled] = useState<boolean | null>(null);
  const [isRedirectingGoogle, setIsRedirectingGoogle] = useState(false);
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [code, setCode] = useState("");
  const [codeSentTo, setCodeSentTo] = useState("");
  const [devOtpHint, setDevOtpHint] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [error, setError] = useState(initialError ?? "");

  useEffect(() => {
    let active = true;
    getGoogleAuthConfig()
      .then((cfg) => {
        if (active) setGoogleEnabled(cfg.enabled);
      })
      .catch(() => {
        if (active) setGoogleEnabled(false);
      });
    return () => {
      active = false;
    };
  }, []);

  function handleGoogleSignIn() {
    setError("");
    if (!googleEnabled) {
      setError(
        "Google OAuth is not configured yet (set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env). Use work email verification below to sign in locally.",
      );
      return;
    }
    setIsRedirectingGoogle(true);
    window.location.href = getGoogleLoginUrl();
  }

  async function handleRequestOtp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSending(true);
    setError("");
    try {
      const result = await requestOtp(email.trim(), fullName.trim() || undefined);
      setCodeSentTo(result.email);
      setDevOtpHint(result.dev_otp_code);
      if (result.dev_otp_code && !code) {
        setCode(result.dev_otp_code);
      }
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not send verification code.",
      );
    } finally {
      setIsSending(false);
    }
  }

  async function handleVerifyOtp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsVerifying(true);
    setError("");
    try {
      const session = await verifyOtp(
        codeSentTo || email.trim(),
        code.trim(),
        fullName.trim() || undefined,
      );
      setAuthToken(session.access_token);
      onAuthenticated(session);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Verification failed.");
    } finally {
      setIsVerifying(false);
    }
  }

  return (
    <div className="cw-auth-shell">
      <header className="cw-auth-topbar">
        <ClauseWiseLogo size={32} />
        <span className="cw-pill cw-pill-neutral">
          <span className="material-symbols-outlined cw-icon-16" aria-hidden="true">
            verified_user
          </span>
          Enterprise Workspace
        </span>
      </header>

      <main className="cw-auth-main">
        <section className="cw-card cw-auth-card" aria-labelledby="auth-heading">
          <div className="cw-auth-brand-center">
            <ClauseWiseLogo size={42} compact />
            <h1 id="auth-heading" className="cw-auth-title">
              Welcome to ClauseWise
            </h1>
            <p className="cw-auth-subtitle">
              Your intelligent workspace for tender analysis and compliance.
            </p>
          </div>

          {error && (
            <div className="cw-banner cw-banner-error" role="alert">
              <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                error
              </span>
              <span>{error}</span>
            </div>
          )}

          {isRedirectingGoogle && (
            <div className="cw-banner cw-banner-accent" role="status">
              <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                open_in_new
              </span>
              <span>Redirecting to Google OAuth 2.0…</span>
            </div>
          )}

          <button
            type="button"
            className="cw-google-btn"
            disabled={isRedirectingGoogle}
            onClick={handleGoogleSignIn}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
              <path
                fill="#4285F4"
                d="M23.745 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-8.97z"
              />
              <path
                fill="#34A853"
                d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24z"
              />
              <path
                fill="#FBBC05"
                d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14z"
              />
              <path
                fill="#EA4335"
                d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96z"
              />
            </svg>
            <span>
              {isRedirectingGoogle ? "Connecting to Google OAuth…" : "Continue with Google"}
            </span>
          </button>

          <div className="cw-divider">
            <span>or sign in with work email</span>
          </div>

          {!codeSentTo ? (
            <form className="cw-form" onSubmit={handleRequestOtp}>
              <div className="cw-field">
                <label htmlFor="auth-email">Work email</label>
                <input
                  id="auth-email"
                  type="email"
                  required
                  placeholder="e.g. aarav.mehta@vertextech.in"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                />
              </div>

              <div className="cw-field">
                <label htmlFor="auth-name">
                  Full name <span className="cw-muted-tag">(optional)</span>
                </label>
                <input
                  id="auth-name"
                  type="text"
                  placeholder="e.g. Aarav Mehta"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                />
              </div>

              <button
                className="button button-primary cw-btn-full"
                type="submit"
                disabled={isSending || !email.trim()}
              >
                {isSending ? "Sending verification code…" : "Send verification code"}
              </button>
            </form>
          ) : (
            <form className="cw-form" onSubmit={handleVerifyOtp}>
              <div className="cw-otp-banner">
                <div>
                  <strong>Verification code sent to {codeSentTo}</strong>
                  {devOtpHint && (
                    <p className="cw-otp-hint">
                      Local workspace OTP: <code>{devOtpHint}</code>
                    </p>
                  )}
                </div>
                <button
                  className="button button-secondary"
                  type="button"
                  onClick={() => {
                    setCodeSentTo("");
                    setCode("");
                    setDevOtpHint(null);
                    setError("");
                  }}
                >
                  Change email
                </button>
              </div>

              <div className="cw-field">
                <label htmlFor="auth-otp-code">6-digit verification code</label>
                <input
                  id="auth-otp-code"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  placeholder="123456"
                  value={code}
                  onChange={(event) => setCode(event.target.value)}
                />
              </div>

              <button
                className="button button-primary cw-btn-full"
                type="submit"
                disabled={isVerifying || code.trim().length !== 6}
              >
                {isVerifying ? "Verifying…" : "Verify & continue"}
              </button>
            </form>
          )}

          <div className="cw-oauth-notice">
            <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
              lock
            </span>
            <p>
              Sign-in uses Google OAuth 2.0 or verified work-email OTP. ClauseWise checks
              workspace membership before granting access.
            </p>
          </div>
        </section>
      </main>

      <footer className="cw-auth-footer">
        <span>ClauseWise Enterprise Tender Intelligence</span>
        <span>Human-in-the-loop compliance · Deterministic rule evaluation</span>
      </footer>
    </div>
  );
}
