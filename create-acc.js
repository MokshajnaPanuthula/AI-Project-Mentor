// AI Project Mentor - Create Account Page

const API_URL = "https://ai-project-mentor-x2tv.onrender.com";

const form = document.getElementById("signupForm");
const nameInput = document.getElementById("name");
const emailInput = document.getElementById("email");
const passInput = document.getElementById("pass");
const pass1Input = document.getElementById("pass1");
const signupBtn = document.getElementById("btnSignup");
const message = document.getElementById("message");

function showMessage(text, type) {
    message.textContent = text;
    message.className = type || "";
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const name = nameInput.value.trim();
    const email = emailInput.value.trim();
    const password = passInput.value;
    const confirmPassword = pass1Input.value;

    // Frontend validation
    if (!name) {
        showMessage("Please enter your name.", "error");
        return;
    }

    if (password.length < 8) {
        showMessage("Password must be at least 8 characters.", "error");
        return;
    }

    if (password !== confirmPassword) {
        showMessage("Passwords do not match.", "error");
        return;
    }

    signupBtn.disabled = true;
    showMessage("Creating your account...", "");

    let firebaseUserCreated = false;

    try {
        // 1. Create account using Firebase Authentication
        const credential =
            await firebaseAuth.createUserWithEmailAndPassword(
                email,
                password
            );

        firebaseUserCreated = true;

        // 2. Save user's name in Firebase profile
        await credential.user.updateProfile({
            displayName: name
        });

        // 3. Get Firebase ID token
        const idToken = await credential.user.getIdToken(true);

        // 4. Send token and name to Flask backend
        const response = await fetch(API_URL + "/api/firebase/register", {
            method: "POST",
            credentials: "include",
            headers: {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + idToken
            },
            body: JSON.stringify({
                name: name
            })
        });

        const data = await response.json();

        if (response.ok && data.success) {
            showMessage("Account created successfully! Redirecting...", "success");

            window.location.href = "homepage.html";
        } else {
            // Firebase account exists, but backend registration failed
            await firebaseAuth.signOut();

            showMessage(
                data.message || "Account created, but server registration failed. Please try logging in.",
                "error"
            );

            signupBtn.disabled = false;
        }

    } catch (error) {
        console.error("Registration error:", error);

        if (firebaseUserCreated) {
            await firebaseAuth.signOut();
            showMessage(
                "Your Firebase account was created, but backend registration failed. Please try logging in.",
                "error"
            );
        } else {
            let errorMessage = "Could not create your account.";

            if (error.code === "auth/email-already-in-use") {
                errorMessage = "This email is already registered. Please log in.";
            } else if (error.code === "auth/invalid-email") {
                errorMessage = "Please enter a valid email address.";
            } else if (error.code === "auth/weak-password") {
                errorMessage = "Please choose a stronger password.";
            } else if (error.code === "auth/network-request-failed") {
                errorMessage = "Network error. Please check your internet connection.";
            }

            showMessage(errorMessage, "error");
        }

        signupBtn.disabled = false;
    }
});