
// AI Project Mentor - Firebase Login Page

const API_URL = "https://ai-project-mentor-x2tv.onrender.com";

const form = document.getElementById("loginForm");
const emailInput = document.getElementById("email");
const passInput = document.getElementById("pass");
const loginBtn = document.getElementById("btnlgn");
const message = document.getElementById("message");

function showMessage(text, type) {
    message.textContent = text;
    message.className = type || "";
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const email = emailInput.value.trim();
    const password = passInput.value;

    if (!email || !password) {
        showMessage("Please enter your email and password.", "error");
        return;
    }

    loginBtn.disabled = true;
    showMessage("Logging in...", "");

    try {
        // STEP 1: Authenticate directly with Firebase.
        const credential =
            await firebaseAuth.signInWithEmailAndPassword(
                email,
                password
            );

        // STEP 2: Get Firebase ID token.
        const idToken = await credential.user.getIdToken(true);

        // STEP 3: Verify the token with Flask and sync the profile.
        const response = await fetch(API_URL + "/api/firebase/session", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + idToken
            },
            body: JSON.stringify({})
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || "Unable to verify your Firebase account."
            );
        }

        showMessage("Login successful! Redirecting...", "success");

        window.location.href = "homepage.html";

    } catch (error) {
        console.error("Login error:", error);

        let errorMessage = "Login failed. Please try again.";

        if (error.code === "auth/invalid-email") {
            errorMessage = "Please enter a valid email address.";
        } else if (
            error.code === "auth/invalid-credential" ||
            error.code === "auth/user-not-found" ||
            error.code === "auth/wrong-password"
        ) {
            errorMessage = "Invalid email or password.";
        } else if (error.code === "auth/too-many-requests") {
            errorMessage = "Too many attempts. Please try again later.";
        } else if (error.code === "auth/network-request-failed") {
            errorMessage = "Network error. Check your internet connection.";
        } else if (error.message) {
            errorMessage = error.message;
        }

        showMessage(errorMessage, "error");
        loginBtn.disabled = false;
    }
});
