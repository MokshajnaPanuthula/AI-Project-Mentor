// AI Project Mentor - Login Page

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
        // STEP 1: Try Firebase Authentication
        try {
            const credential =
                await firebaseAuth.signInWithEmailAndPassword(
                    email,
                    password
                );

            const idToken = await credential.user.getIdToken(true);

            // STEP 2: Create Flask session using Firebase token
            const response = await fetch(
                API_URL + "/api/firebase/session",
                {
                    method: "POST",
                    credentials: "include",
                    headers: {
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + idToken
                    }
                }
            );

            const data = await response.json();

            if (response.ok && data.success) {
                showMessage("Login successful! Redirecting...", "success");
                window.location.href = "homepage.html";
                return;
            }

            await firebaseAuth.signOut();

            showMessage(
                data.message || "Unable to create login session.",
                "error"
            );

            loginBtn.disabled = false;
            return;

        } catch (firebaseError) {

            // If Firebase doesn't recognize the account,
            // try the existing SQLite login system.
            const legacyLoginErrors = [
                "auth/user-not-found",
                "auth/invalid-credential",
                "auth/wrong-password"
            ];

            if (!legacyLoginErrors.includes(firebaseError.code)) {
                throw firebaseError;
            }
        }

        // STEP 3: Existing SQLite login fallback
        const response = await fetch(API_URL + "/api/login", {
            method: "POST",
            credentials: "include",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                email: email,
                password: password
            })
        });

        const data = await response.json();

        if (response.ok && data.success) {
            showMessage("Login successful! Redirecting...", "success");
            window.location.href = "homepage.html";
        } else {
            showMessage(
                data.message || "Invalid email or password.",
                "error"
            );
            loginBtn.disabled = false;
        }

    } catch (error) {
        console.error("Login error:", error);

        let errorMessage = "Cannot reach the server. Please try again.";

        if (error.code === "auth/invalid-email") {
            errorMessage = "Please enter a valid email address.";
        } else if (error.code === "auth/too-many-requests") {
            errorMessage = "Too many attempts. Please try again later.";
        } else if (error.code === "auth/network-request-failed") {
            errorMessage = "Network error. Check your internet connection.";
        }

        showMessage(errorMessage, "error");
        loginBtn.disabled = false;
    }
});
