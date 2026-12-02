import { useEffect, useState } from "react";

import { getMe } from "../api/auth";
import type { AuthMeResponse, AuthSessionResponse } from "../api/auth";
import {
  clearAuthToken,
  getAuthToken,
  setAuthToken,
  setUnauthorizedHandler,
} from "../api/client";
import ClauseWiseLogo from "../components/ClauseWiseLogo";
import AuthScreen from "../features/auth/AuthScreen";
import Workspace from "../features/workspace/Workspace";

function consumeOAuthHash(): { token: string | null; error: string | null } {
  const hash = window.location.hash;
  if (!hash) return { token: null, error: null };
  const params = new URLSearchParams(hash.slice(1));
  const token = params.get("auth_token");
  const error = params.get("auth_error");
  if (token || error) {
    window.history.replaceState(
      null,
      "",
      window.location.pathname + window.location.search,
    );
  }
  return { token, error };
}

export default function App() {
  const [oauthState] = useState(() => consumeOAuthHash());
  const [auth, setAuth] = useState<AuthMeResponse | null>(null);
  const [authError, setAuthError] = useState<string | null>(() => {
    if (!oauthState.error) return null;
    if (oauthState.error === "google_not_configured") {
      return "Google OAuth credentials are not configured in backend/.env yet. Sign in with your work email below or add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.";
    }
    return `Google authentication could not be completed (${oauthState.error}). Please try again.`;
  });
  const [isCheckingAuth, setIsCheckingAuth] = useState(() =>
    Boolean(oauthState.token || getAuthToken()),
  );

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearAuthToken();
      setAuth(null);
      setIsCheckingAuth(false);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (oauthState.token) {
      setAuthToken(oauthState.token);
    }
    const token = oauthState.token ?? getAuthToken();
    if (!token) {
      setIsCheckingAuth(false);
      return;
    }
    let active = true;
    setIsCheckingAuth(true);
    getMe()
      .then((me) => {
        if (active) {
          setAuth(me);
          setAuthError(null);
        }
      })
      .catch(() => {
        clearAuthToken();
        if (active) setAuth(null);
      })
      .finally(() => {
        if (active) setIsCheckingAuth(false);
      });
    return () => {
      active = false;
    };
  }, [oauthState.token]);

  function handleAuthenticated(session: AuthSessionResponse) {
    setAuthError(null);
    setAuth({
      user: session.user,
      memberships: session.memberships,
    });
  }

  if (isCheckingAuth) {
    return (
      <div className="cw-auth-shell">
        <header className="cw-auth-topbar">
          <ClauseWiseLogo size={32} />
        </header>
        <main className="cw-auth-main">
          <p className="notice" role="status">
            Restoring your ClauseWise session…
          </p>
        </main>
      </div>
    );
  }

  if (!auth) {
    return (
      <AuthScreen
        initialError={authError}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  return <Workspace auth={auth} onAuthChanged={setAuth} />;
}
