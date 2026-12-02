/* Authentication flow (login, registration, logout, session restore) */

const AuthModule = (() => {
  let currentUser = null;

  function getUser() {
    return currentUser;
  }

  function clearSession() {
    currentUser = null;
    setStoredToken(null);
  }

  async function restoreSession() {
    const token = getStoredToken();
    if (!token) return null;
    try {
      currentUser = await apiRequest("/api/auth/me");
      return currentUser;
    } catch (_) {
      clearSession();
      return null;
    }
  }

  async function login(email, password) {
    const data = await apiRequest("/api/auth/login", {
      method: "POST",
      body: { email, password },
      skipAuthReset: true,
    });
    setStoredToken(data.access_token);
    currentUser = data.user;
    return currentUser;
  }

  async function register(name, email, password) {
    const data = await apiRequest("/api/auth/register", {
      method: "POST",
      body: { name, email, password },
      skipAuthReset: true,
    });
    setStoredToken(data.access_token);
    currentUser = data.user;
    return currentUser;
  }

  async function logout() {
    try {
      if (getStoredToken()) {
        await apiRequest("/api/auth/logout", { method: "POST", skipAuthReset: true });
      }
    } catch (_) {
      // Clear local session regardless of network failure
    } finally {
      clearSession();
    }
  }

  return {
    getUser,
    clearSession,
    restoreSession,
    login,
    register,
    logout,
  };
})();

