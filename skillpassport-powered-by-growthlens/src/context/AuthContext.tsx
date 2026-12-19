"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { User, Session } from "@supabase/supabase-js";
import { supabase } from "@/lib/supabase/client";

export interface UserProfileData {
  id: string;
  email: string;
  display_name: string | null;
  preferred_name?: string | null;
  headline: string | null;
  current_role: string;
  job_title?: string | null;
  specialization?: string | null;
  department_or_team?: string | null;
  location?: string | null;
  work_preference?: string | null;
  experience_level?: string | null;
  professional_goal?: string | null;
  professional_summary?: string | null;
  portfolio_url?: string | null;
  linkedin_url?: string | null;
  github_url?: string | null;
  privacy_preferences?: Record<string, any> | null;
  app_settings?: Record<string, any> | null;
  onboarding_status: "not_started" | "in_progress" | "completed";
  onboarding_current_step: number;
  onboarding_current_category: string;
  github_skipped?: boolean;
  jira_skipped?: boolean;
  onboarding_completed_at: string | null;
  created_at?: string;
  updated_at?: string;
}

interface AuthContextType {
  user: User | null;
  session: Session | null;
  profile: UserProfileData | null;
  profileError: string | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  isEmailVerified: boolean;
  signIn: (email: string, password: string) => Promise<{ error: Error | null }>;
  signInWithOAuth: (
    provider: "github" | "google",
    redirectTo?: string,
    role?: string
  ) => Promise<{ error: Error | null; data?: any }>;
  signUp: (
    email: string,
    password: string,
    displayName?: string,
    role?: string
  ) => Promise<{ error: Error | null; needsEmailVerification?: boolean; user?: User | null }>;
  resendVerificationEmail: (email: string) => Promise<{ error: Error | null }>;
  signOut: () => Promise<void>;
  resetPasswordForEmail: (email: string) => Promise<{ error: Error | null }>;
  updatePassword: (newPassword: string) => Promise<{ error: Error | null }>;
  refreshProfile: () => Promise<void>;
  updateProfile: (updates: Partial<UserProfileData>) => Promise<{ error: Error | null }>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || "http://127.0.0.1:8001";
const API_BASE =
  typeof window !== "undefined"
    ? "/api/v1"
    : `${BACKEND_URL.replace(/\/$/, "")}/api/v1`;

async function fetchProfileMe(token: string, method: string = "GET", body?: any): Promise<Response> {
  const headers: HeadersInit = {
    Authorization: `Bearer ${token}`,
    ...(body ? { "Content-Type": "application/json" } : {}),
  };
  const bodyStr = body ? JSON.stringify(body) : undefined;

  // In the browser, always use relative endpoint (/api/v1) to avoid CORS & mixed-content issues
  const endpoint = typeof window !== "undefined" ? "/api/v1/profile/me" : `${API_BASE}/profile/me`;

  try {
    return await fetch(endpoint, {
      method,
      headers,
      body: bodyStr,
      cache: "no-store",
    });
  } catch (err: any) {
    return new Response(
      JSON.stringify({
        error: "Backend service unreachable",
        detail: err?.message || "Connection refused",
      }),
      {
        status: 503,
        statusText: "Service Unavailable",
        headers: { "Content-Type": "application/json" },
      }
    );
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [profile, setProfile] = useState<UserProfileData | null>(() => {
    if (typeof window !== "undefined") {
      try {
        const cached = sessionStorage.getItem("sp_user_profile");
        if (cached) return JSON.parse(cached);
      } catch {
        // ignore storage parse error
      }
    }
    return null;
  });
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [profileError, setProfileError] = useState<string | null>(null);
  const profileRequestIdRef = React.useRef(0);

  const isEmailVerified = Boolean(
    user && (user.email_confirmed_at || (user as any).confirmed_at)
  );

  const fetchProfile = useCallback(async (currentSession: Session | null) => {
    const requestId = ++profileRequestIdRef.current;
    if (!currentSession?.access_token) {
      if (requestId === profileRequestIdRef.current) {
        setProfile(null);
        setProfileError(null);
      }
      return;
    }
    try {
      setProfileError(null);
      const resp = await fetchProfileMe(currentSession.access_token);
      if (requestId !== profileRequestIdRef.current) return;

      if (resp.ok) {
        const data = await resp.json();
        if (requestId !== profileRequestIdRef.current) return;
        setProfile(data);
        setProfileError(null);
        if (typeof window !== "undefined") {
          sessionStorage.setItem("sp_user_profile", JSON.stringify(data));
        }
      } else {
        console.warn("Failed to fetch user profile:", resp.status);
        if (resp.status === 503 || resp.status === 429 || resp.status === 502 || resp.status === 504) {
          // Backend temporarily unreachable or rate-limited, recover from cached profile
          if (typeof window !== "undefined") {
            try {
              const cached = sessionStorage.getItem("sp_user_profile");
              if (cached) {
                setProfile(JSON.parse(cached));
                setProfileError(null);
                return;
              }
            } catch {}
          }
          if (currentSession?.user) {
            setProfile({
              id: currentSession.user.id,
              email: currentSession.user.email || "",
              display_name: currentSession.user.user_metadata?.full_name || currentSession.user.email?.split("@")[0] || "User",
              headline: null,
              current_role: (currentSession.user.user_metadata?.role as any) || "employee",
              onboarding_status: "in_progress",
              onboarding_current_step: 1,
              onboarding_current_category: "resume",
              github_skipped: false,
              jira_skipped: false,
              onboarding_completed_at: null,
            });
            setProfileError(null);
            return;
          }
        } else if (resp.status === 401) {
          console.warn("User session is invalid or stale (401), signing out locally");
          try {
            await supabase.auth.signOut({ scope: "local" });
          } catch {}
          if (requestId === profileRequestIdRef.current) {
            setSession(null);
            setUser(null);
            setProfile(null);
            setProfileError(null);
            if (typeof window !== "undefined") {
              sessionStorage.removeItem("sp_user_profile");
            }
          }
        } else {
          let errorMsg = `Unable to load workspace profile (HTTP ${resp.status})`;
          try {
            const errJson = await resp.json();
            if (errJson.detail) errorMsg = errJson.detail;
          } catch {}
          if (requestId === profileRequestIdRef.current) {
            setProfileError(errorMsg);
          }
        }
      }
    } catch (err: any) {
      if (requestId !== profileRequestIdRef.current) return;
      console.error("Error fetching user profile:", err);
      if (typeof window !== "undefined") {
        try {
          const cached = sessionStorage.getItem("sp_user_profile");
          if (cached) {
            setProfile(JSON.parse(cached));
            setProfileError(null);
            return;
          }
        } catch {}
      }
      if (currentSession?.user) {
        setProfile({
          id: currentSession.user.id,
          email: currentSession.user.email || "",
          display_name: currentSession.user.user_metadata?.full_name || currentSession.user.email?.split("@")[0] || "User",
          headline: null,
          current_role: (currentSession.user.user_metadata?.role as any) || "employee",
          onboarding_status: "in_progress",
          onboarding_current_step: 1,
          onboarding_current_category: "resume",
          github_skipped: false,
          jira_skipped: false,
          onboarding_completed_at: null,
        });
        setProfileError(null);
        return;
      }
      setProfileError(
        err?.message || "Network error loading workspace profile. Please check your connection."
      );
    }
  }, []);

  useEffect(() => {
    let mounted = true;

    async function initAuth() {
      try {
        const { data: { session: initialSession }, error } = await supabase.auth.getSession();
        if (error) {
          console.warn("Stale or invalid Supabase session detected; clearing local token:", error.message);
          try {
            await supabase.auth.signOut({ scope: "local" });
          } catch {}
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("sp_user_profile");
          }
        }
        if (mounted) {
          setSession(initialSession);
          setUser(initialSession?.user ?? null);
          if (initialSession) {
            try {
              await fetchProfile(initialSession);
            } catch (err) {
              console.warn("Background profile fetch:", err);
            }
          }
          if (mounted) {
            setIsLoading(false);
          }
        }
      } catch (err) {
        console.error("Auth initialization error:", err);
        if (mounted) setIsLoading(false);
      }
    }

    initAuth();

    const { data: { subscription } } = supabase.auth.onAuthStateChange(
      async (event, newSession) => {
        if (!mounted) return;
        setSession(newSession);
        setUser(newSession?.user ?? null);
        if (newSession) {
          try {
            await fetchProfile(newSession);
          } catch (err) {
            console.warn("Background profile fetch:", err);
          }
        } else {
          setProfile(null);
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("sp_user_profile");
          }
        }
        if (mounted) {
          setIsLoading(false);
        }
      }
    );

    return () => {
      mounted = false;
      subscription.unsubscribe();
    };
  }, [fetchProfile]);

  const signInWithOAuth = async (
    provider: "github" | "google",
    redirectTo?: string,
    role?: string
  ) => {
    try {
      const callbackOrigin = typeof window !== "undefined" ? window.location.origin : "";
      const finalNext = redirectTo || "/app/evidence";
      const callbackUrl = `${callbackOrigin}/auth/callback?next=${encodeURIComponent(finalNext)}`;

      if (typeof window !== "undefined" && role) {
        sessionStorage.setItem("sp_active_role", role);
      }

      const { data, error } = await supabase.auth.signInWithOAuth({
        provider,
        options: {
          redirectTo: callbackUrl,
          queryParams:
            provider === "google"
              ? {
                  access_type: "offline",
                  prompt: "consent",
                }
              : undefined,
        },
      });

      if (error) {
        return { error };
      }
      return { error: null, data };
    } catch (err: any) {
      return { error: err };
    }
  };

  const signIn = async (email: string, password: string) => {
    try {
      const normalizedEmail = email.trim().toLowerCase();
      const { data, error } = await supabase.auth.signInWithPassword({
        email: normalizedEmail,
        password,
      });
      if (error) {
        return { error };
      }
      if (data.session) {
        setSession(data.session);
        setUser(data.user);
        await fetchProfile(data.session);
      }
      return { error: null };
    } catch (err: any) {
      return { error: err };
    }
  };

  const signUp = async (
    email: string,
    password: string,
    displayName?: string,
    role: string = "employee"
  ) => {
    try {
      const normalizedEmail = email.trim().toLowerCase();
      const trimmedName = displayName?.trim() || normalizedEmail.split("@")[0];
      const callbackOrigin = typeof window !== "undefined" ? window.location.origin : "";
      const redirectTo = callbackOrigin
        ? `${callbackOrigin}/auth/callback?next=/app/onboarding`
        : undefined;

      let { data, error } = await supabase.auth.signUp({
        email: normalizedEmail,
        password,
        options: {
          data: {
            full_name: trimmedName,
            role: role,
          },
          emailRedirectTo: redirectTo,
        },
      });

      // Handle hosted Supabase 429 rate limit
      const isRateLimited = error && (
        (error as any).status === 429 ||
        error.message?.toLowerCase().includes("rate limit") ||
        error.message?.toLowerCase().includes("over_email_send_rate_limit")
      );

      if (isRateLimited) {
        return {
          error: new Error("Email delivery rate limit reached. Please wait a few moments before retrying."),
          needsEmailVerification: false,
          user: null,
        };
      }

      if (error) {
        return { error, needsEmailVerification: false, user: null };
      }

      // Check if user identities array is empty - indicates existing user when enumeration protection is enabled
      if (data.user && Array.isArray(data.user.identities) && data.user.identities.length === 0) {
        return {
          error: new Error("An account with this email address already exists. Please sign in or reset your password."),
          needsEmailVerification: false,
          user: data.user,
        };
      }

      // Authoritative verification check: session presence and email_confirmed_at
      const isConfirmed = Boolean(data.user?.email_confirmed_at || (data.user as any)?.confirmed_at);
      const hasActiveSession = Boolean(data.session);

      if (!isConfirmed && !hasActiveSession) {
        // Genuine email confirmation required by Supabase Auth
        return {
          error: null,
          needsEmailVerification: true,
          user: data.user,
        };
      }

      // If already confirmed (e.g. email confirmation disabled in current environment)
      if (data.session) {
        setSession(data.session);
        setUser(data.user);
        await fetchProfile(data.session);
      }

      return {
        error: null,
        needsEmailVerification: !isConfirmed,
        user: data.user,
      };
    } catch (err: any) {
      return { error: err, needsEmailVerification: false, user: null };
    }
  };

  const resendVerificationEmail = async (email: string) => {
    try {
      const normalizedEmail = email.trim().toLowerCase();
      const callbackOrigin = typeof window !== "undefined" ? window.location.origin : "";
      const redirectTo = callbackOrigin
        ? `${callbackOrigin}/auth/callback?next=/app/onboarding`
        : undefined;

      const { error } = await supabase.auth.resend({
        type: "signup",
        email: normalizedEmail,
        options: {
          emailRedirectTo: redirectTo,
        },
      });

      return { error };
    } catch (err: any) {
      return { error: err };
    }
  };

  const signOut = async () => {
    profileRequestIdRef.current++;
    try {
      // Use local scope to safely clear local session and avoid 403 Forbidden
      // if the token was invalidated, expired, or deleted on the server.
      await supabase.auth.signOut({ scope: "local" });
    } catch (err) {
      console.warn("Supabase auth signOut warning (continuing local cleanup):", err);
    } finally {
      setUser(null);
      setSession(null);
      setProfile(null);
      setProfileError(null);
      // Clean local storage cache and session storage
      if (typeof window !== "undefined") {
        sessionStorage.clear();
        Object.keys(localStorage).forEach((key) => {
          if (
            key.startsWith("sb-") ||
            key.startsWith("sp_") ||
            key.startsWith("sp-") ||
            key.includes("supabase")
          ) {
            localStorage.removeItem(key);
          }
        });
      }
    }
  };

  const resetPasswordForEmail = async (email: string) => {
    try {
      const normalizedEmail = email.trim().toLowerCase();
      const redirectTo = typeof window !== "undefined"
        ? `${window.location.origin}/auth/reset-password`
        : undefined;
      const { error } = await supabase.auth.resetPasswordForEmail(normalizedEmail, {
        redirectTo,
      });

      const isRateLimited = error && (
        (error as any).status === 429 ||
        error.message?.toLowerCase().includes("rate limit") ||
        error.message?.toLowerCase().includes("over_email_send_rate_limit")
      );

      if (isRateLimited) {
        return {
          error: new Error("Password reset email rate limit reached. Please wait a few moments before retrying."),
        };
      }

      return { error };
    } catch (err: any) {
      return { error: err };
    }
  };

  const updatePassword = async (newPassword: string) => {
    try {
      const { error } = await supabase.auth.updateUser({
        password: newPassword,
      });
      return { error };
    } catch (err: any) {
      return { error: err };
    }
  };

  const refreshProfile = async () => {
    setProfileError(null);
    await fetchProfile(session);
  };

  const updateProfile = async (updates: Partial<UserProfileData>) => {
    if (!session?.access_token) {
      return { error: new Error("Not authenticated") };
    }
    try {
      const resp = await fetchProfileMe(session.access_token, "PATCH", updates);
      if (!resp.ok) {
        const errJson = await resp.json().catch(() => ({}));
        return { error: new Error(errJson.detail || "Failed to update profile") };
      }
      const data = await resp.json();
      setProfile(data);
      setProfileError(null);
      if (typeof window !== "undefined") {
        sessionStorage.setItem("sp_user_profile", JSON.stringify(data));
      }
      return { error: null };
    } catch (err: any) {
      return { error: err };
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        session,
        profile,
        profileError,
        isLoading,
        isAuthenticated: !!user && !!session,
        isEmailVerified,
        signIn,
        signInWithOAuth,
        signUp,
        resendVerificationEmail,
        signOut,
        resetPasswordForEmail,
        updatePassword,
        refreshProfile,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
