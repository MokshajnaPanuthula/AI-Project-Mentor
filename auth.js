
// AI Project Mentor - Firebase authentication helpers

const API_BASE = "https://ai-project-mentor-x2tv.onrender.com";

// Wait until Firebase has restored the user's login state.
function getFirebaseUser() {
    return new Promise((resolve) => {
        const unsubscribe = firebaseAuth.onAuthStateChanged((user) => {
            unsubscribe();
            resolve(user);
        });
    });
}

// Get the current Firebase ID token.
async function getFirebaseIdToken() {
    const user = firebaseAuth.currentUser;

    if (!user) {
        throw new Error("User is not logged in.");
    }

    return await user.getIdToken();
}

// Make authenticated requests to the Flask backend.
async function apiFetch(endpoint, options = {}) {
    const token = await getFirebaseIdToken();

    const headers = {
        ...(options.headers || {}),
        "Authorization": "Bearer " + token
    };

    if (options.body && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
    }

    return fetch(API_BASE + endpoint, {
        ...options,
        headers
    });
}

// Redirect visitors who are not logged in.
// Returns user details when authenticated.
async function requireLogin() {
    try {
        const firebaseUser = await getFirebaseUser();

        if (!firebaseUser) {
            window.location.href = "login.html";
            return null;
        }

        const response = await apiFetch("/api/me");

        if (response.status === 401) {
            await firebaseAuth.signOut();
            window.location.href = "login.html";
            return null;
        }

        if (!response.ok) {
            throw new Error("Unable to verify your account.");
        }

        const data = await response.json();
        return data.user;

    } catch (error) {
        console.error("Authentication error:", error);
        return null;
    }
}

// Log out using Firebase Authentication.
async function logout() {
    try {
        await firebaseAuth.signOut();
    } catch (error) {
        console.error("Logout error:", error);
    }

    window.location.href = "create-acc.html";
}
