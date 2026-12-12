// AI Project Mentor - shared login helpers (used by the home page and the New Project page)
// Open the site at http://127.0.0.1:5500 (not "localhost") so the login cookie works.

const API_BASE = "https://ai-project-mentor-x2tv.onrender.com";

// Sends visitors who are not logged in to the login page.
// Returns the user's details ({id, name, email}) when logged in.
async function requireLogin() {
    try {
        const response = await fetch(API_BASE + "/api/me", { credentials: "include" });
        if (response.status === 401) {
            window.location.href = "login.html";
            return null;
        }
        const data = await response.json();
        return data.user;
    } catch (error) {
        // Backend not running: nothing to check yet.
        return null;
    }
}

// Logs the user out and returns to the first page (create account).
async function logout() {
    try {
        await fetch(API_BASE + "/api/logout", { method: "POST", credentials: "include" });
    } catch (error) {
        // ignore: we still leave the page below
    }
    window.location.href = "create-acc.html";
}
