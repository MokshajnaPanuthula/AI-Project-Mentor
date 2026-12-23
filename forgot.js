
// AI Project Mentor - Firebase Forgot Password Page

const emailInput = document.getElementById("email");
const btnGenerate = document.getElementById("btnGenerate");
const message = document.getElementById("message");

// Display messages
function showMessage(text, type) {
    message.textContent = text;
    message.className = type || "";
}

// Send Firebase password-reset email
async function generateResetLink() {
    const email = emailInput.value.trim().toLowerCase();

    if (!email || !emailInput.checkValidity()) {
        showMessage("Please enter a valid email address.", "error");
        return;
    }

    btnGenerate.disabled = true;
    showMessage("Sending password reset email...", "");

    try {
        await firebaseAuth.sendPasswordResetEmail(email);

        showMessage(
            "If an account exists for this email, a password reset link will be sent. Please check your inbox and spam folder.",
            "success"
        );

        btnGenerate.textContent = "Email Sent";

    } catch (error) {
        console.error("Firebase password reset error:", error);

        let errorMessage = "Could not send the reset email. Please try again.";

        if (error.code === "auth/invalid-email") {
            errorMessage = "Please enter a valid email address.";
        } else if (error.code === "auth/too-many-requests") {
            errorMessage = "Too many requests. Please try again later.";
        } else if (error.code === "auth/network-request-failed") {
            errorMessage = "Network error. Check your internet connection.";
        } else if (error.code === "auth/operation-not-allowed") {
            errorMessage = "Email/password authentication is not enabled in Firebase.";
        }

        showMessage(errorMessage, "error");
        btnGenerate.disabled = false;
    }
}

// Button event
btnGenerate.addEventListener("click", generateResetLink);

// Enter key support
emailInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
        event.preventDefault();
        generateResetLink();
    }
});
