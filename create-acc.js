
// AI Project Mentor - Firebase Create Account Page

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

    if (!email) {
        showMessage("Please enter your email address.", "error");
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

    try {
        // STEP 1: Create account in Firebase Authentication.
        const credential =
            await firebaseAuth.createUserWithEmailAndPassword(
                email,
                password
            );

        // STEP 2: Save the user's name in Firebase Authentication.
        await credential.user.updateProfile({
            displayName: name
        });

        // STEP 3: Get Firebase ID token.
        const idToken = await credential.user.getIdToken(true);

        // STEP 4: Send the token and name to Flask.
        // Flask will verify the token and save the profile in Firestore.
        const response = await fetch(API_URL + "/api/firebase/register", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + idToken
            },
            body: JSON.stringify({
                name: name
            })
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message ||
                "Account created, but profile synchronization failed."
            );
        }

        showMessage(
            "Account created successfully! Redirecting...",
            "success"
        );

        window.location.href = "homepage.html";

    } catch (error) {
        console.error("Registration error:", error);

        let errorMessage = "Could not create your account.";

        if (error.code === "auth/email-already-in-use") {
            errorMessage = "This email is already registered. Please log in.";
        } else if (error.code === "auth/invalid-email") {
            errorMessage = "Please enter a valid email address.";
        } else if (error.code === "auth/weak-password") {
            errorMessage = "Please choose a stronger password.";
        } else if (error.code === "auth/network-request-failed") {
            errorMessage = "Network error. Please check your internet connection.";
        } else if (error.message) {
            errorMessage = error.message;
        }

        showMessage(errorMessage, "error");
        signupBtn.disabled = false;
    }
});
