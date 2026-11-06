# Production OAuth Setup Guide for `hack-matrix-5-0-misc-02.vercel.app`

This guide is pre-filled with your live domain: **`https://hack-matrix-5-0-misc-02.vercel.app`**.

---

## 📌 Your Production Values Quick Reference

| Configuration Key | Exact Value to Enter |
| :--- | :--- |
| **Production Domain** | `https://hack-matrix-5-0-misc-02.vercel.app` |
| **Supabase Project URL** | `https://igsiwwztcxliwbuylshn.supabase.co` |
| **OAuth Authorization Callback URL** *(for GitHub & Google)* | `https://igsiwwztcxliwbuylshn.supabase.co/auth/v1/callback` |
| **Client Redirect URL** | `https://hack-matrix-5-0-misc-02.vercel.app/auth/callback` |

---

## 🛠️ Step 1: Whitelist Your Domain in Supabase

1. Open your [Supabase Dashboard](https://supabase.com/dashboard/project/igsiwwztcxliwbuylshn).
2. Go to **Authentication** (lock icon) -> **URL Configuration**.
3. Set **Site URL** to:
   ```
   https://hack-matrix-5-0-misc-02.vercel.app
   ```
4. Under **Redirect URLs**, click **Add URL** and add each of these:
   ```
   https://hack-matrix-5-0-misc-02.vercel.app/auth/callback
   https://hack-matrix-5-0-misc-02.vercel.app/**
   https://*.vercel.app/auth/callback
   http://localhost:3001/auth/callback
   http://localhost:3000/auth/callback
   ```
5. Click **Save Changes** at the bottom.

---

## 🐙 Step 2: Create Your GitHub OAuth App

1. Visit [GitHub Developer Settings -> OAuth Apps](https://github.com/settings/developers).
2. Click **New OAuth App**.
3. Fill in the fields:
   * **Application name**: `SkillPassport Powered by GrowthLens`
   * **Homepage URL**:
     ```
     https://hack-matrix-5-0-misc-02.vercel.app
     ```
   * **Authorization callback URL**:
     ```
     https://igsiwwztcxliwbuylshn.supabase.co/auth/v1/callback
     ```
4. Click **Register application**.
5. Copy your **Client ID**.
6. Click **Generate a new client secret** and copy the **Client Secret**.
7. In [Supabase Dashboard -> Providers -> GitHub](https://supabase.com/dashboard/project/igsiwwztcxliwbuylshn/auth/providers):
   * Toggle **Enable GitHub** to **ON**.
   * Paste your **Client ID** and **Client Secret**.
   * Click **Save**.

---

## 🌐 Step 3: Create Your Google Cloud OAuth Credentials

1. Open the [Google Cloud Console Credentials Page](https://console.cloud.google.com/apis/credentials).

### A. OAuth Consent Screen Check:
* If asked, ensure your **Authorized domains** list contains:
  * `vercel.app`
  * `supabase.co`

### B. Create Credentials:
1. Click **+ CREATE CREDENTIALS** -> **OAuth client ID**.
2. **Application type**: **Web application**.
3. **Name**: `SkillPassport Production Web Client`.
4. Under **Authorized JavaScript origins**, click **+ ADD URI** and add:
   ```
   https://hack-matrix-5-0-misc-02.vercel.app
   https://igsiwwztcxliwbuylshn.supabase.co
   ```
5. Under **Authorized redirect URIs**, click **+ ADD URI** and add:
   ```
   https://igsiwwztcxliwbuylshn.supabase.co/auth/v1/callback
   ```
6. Click **CREATE**.
7. Copy the generated **Client ID** and **Client Secret**.
8. In [Supabase Dashboard -> Providers -> Google](https://supabase.com/dashboard/project/igsiwwztcxliwbuylshn/auth/providers):
   * Toggle **Enable Google** to **ON**.
   * Paste your **Client ID** and **Client Secret**.
   * Click **Save**.

---

## 🚀 Step 4: Verify Deployment Environment Variables

In your [Vercel Project Settings](https://vercel.com/dashboard) under **Environment Variables**, verify:

| Variable | Environment | Value |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_SUPABASE_URL` | Production & Preview | `https://igsiwwztcxliwbuylshn.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Production & Preview | `sb_publishable_YCS6fNh8EvPONKjFxnVb2Q_e8Uq4WVh` |
| `NEXT_PUBLIC_BACKEND_URL` | Production & Preview | Your deployed FastAPI backend URL (e.g. Render) |

In your backend environment (Render), ensure:
* `FRONTEND_ORIGINS` includes:
  ```
  https://hack-matrix-5-0-misc-02.vercel.app,https://*.vercel.app
  ```

---

## 🧪 Step 5: Test on Your Live Domain

1. Open `https://hack-matrix-5-0-misc-02.vercel.app/login` in an Incognito / private window.
2. Click **GitHub** -> authenticate and confirm redirect to `/app/evidence` or `/app/onboarding`.
3. Sign out, go to `https://hack-matrix-5-0-misc-02.vercel.app/signup`, select **Professional** or **Manager**, and click **Google**.
4. Confirm you authenticate and are routed immediately without email verification delay.
