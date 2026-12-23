
// AI Project Mentor - Forgot Password Page
// Firebase users: Firebase password-reset email
// Legacy SQLite users: Brevo OTP verification

const API_BASE = "https://ai-project-mentor-x2tv.onrender.com";
const RESEND_SECONDS = 60;

const emailInput = document.getElementById("email");
const otpInput = document.getElementById("otp");
const btnGenerate = document.getElementById("btnGenerate");
const btnVerify = document.getElementById("btnVerify");
const message = document.getElementById("message");

const modal = document.getElementById("resetModal");
const newPass = document.getElementById("newPass");
const newPass2 = document.getElementById("newPass2");
const btnReset = document.getElementById("btnReset");
const btnCancel = document.getElementById("btnCancel");
const modalMessage = document.getElementById("modalMessage");

// Reset token remains in memory only.
let resetToken = null;
let resetEmail = "";
let cooldownTimer = null;

// ---------- Messages ----------

function showMessage(text, type) {
    message.textContent = text;
    message.className = type || "";
}

function showModalMessage(text, type) {
    modalMessage.textContent = text;
    modalMessage.className = type || "";
}

// ---------- Backend helper ----------

async function postJSON(path, body) {
    const response = await fetch(API_BASE + path, {
        method: "POST",
        credentials: "include",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
    });

    const data = await response.json();

    return {
        ok: response.ok && data.success,
        data: data
    };
}

// ---------- Cooldown ----------

function startCooldown() {
    let left = RESEND_SECONDS;

    btnGenerate.disabled = true;
    btnGenerate.textContent = "Resend OTP (" + left + "s)";

    clearInterval(cooldownTimer);

    cooldownTimer = setInterval(() => {
        left--;

        if (left <= 0) {
            clearInterval(cooldownTimer);
            btnGenerate.disabled = false;
            btnGenerate.textContent = "Resend Instructions";
        } else {
            btnGenerate.textContent = "Resend OTP (" + left + "s)";
        }
    }, 1000);
}

// ---------- Step 1: Request password reset ----------

async function generateOtp() {
    const email = emailInput.value.trim().toLowerCase();

    if (!email || !emailInput.checkValidity()) {
        showMessage("Please enter a valid email address.", "error");
        return;
    }

    btnGenerate.disabled = true;

    showMessage("Sending password reset instructions...", "");

    let firebaseError = null;

    try {

        // 1. Attempt Firebase password-reset email.
        // Firebase handles Firebase Authentication accounts.

        if (typeof firebaseAuth !== "undefined") {

            try {
                await firebaseAuth.sendPasswordResetEmail(email);

            } catch (error) {
                firebaseError = error;
                console.error("Firebase reset request:", error);
            }

        } else {
            firebaseError = new Error("Firebase Authentication is unavailable.");
        }

        // 2. Request legacy SQLite OTP.
        // Backend sends Brevo OTP only when firebase_uid IS NULL.

        const result = await postJSON("/api/forgot/request", {
            email: email
        });

        if (result.ok) {

            resetEmail = email;

            emailInput.readOnly = true;

            otpInput.disabled = false;
            btnVerify.disabled = false;

            otpInput.value = "";

            showMessage(
                "If this email belongs to an account, check your inbox. Use the password-reset link if received, or enter the 6-digit OTP if received.",
                "success"
            );

            otpInput.focus();

            startCooldown();

            if (firebaseError) {
                console.warn(
                    "Firebase reset email could not be requested. Check Firebase configuration and authentication settings."
                );
            }

        } else {

            showMessage(
                result.data.message || "Could not send reset instructions.",
                "error"
            );

            btnGenerate.disabled = false;
        }

    } catch (error) {

        console.error("Password reset request failed:", error);

        showMessage(
            "Cannot reach the server. Please check your internet connection.",
            "error"
        );

        btnGenerate.disabled = false;
    }
}

// ---------- Step 2: Verify legacy SQLite OTP ----------

async function verifyOtp() {

    const otp = otpInput.value.trim();

    if (!/^\d{6}$/.test(otp)) {
        showMessage("Please enter the 6-digit OTP.", "error");
        return;
    }

    btnVerify.disabled = true;

    showMessage("Checking OTP...", "");

    try {

        const result = await postJSON("/api/forgot/verify", {
            email: resetEmail,
            otp: otp
        });

        if (result.ok) {

            resetToken = result.data.reset_token;

            otpInput.value = "";

            showMessage("OTP verified successfully.", "success");

            openModal();

        } else {

            showMessage(
                result.data.message || "Invalid or expired OTP.",
                "error"
            );
        }

    } catch (error) {

        console.error("OTP verification failed:", error);

        showMessage(
            "Cannot reach the server. Please try again.",
            "error"
        );

    } finally {

        btnVerify.disabled = false;
    }
}

// ---------- Step 3: Password reset modal ----------

function openModal() {

    newPass.value = "";
    newPass2.value = "";

    showModalMessage("", "");

    modal.hidden = false;

    newPass.focus();
}

function closeModal() {

    modal.hidden = true;

    newPass.value = "";
    newPass2.value = "";
}

// ---------- Cancel reset ----------

function cancelReset() {

    closeModal();

    resetToken = null;
    resetEmail = "";

    emailInput.readOnly = false;

    otpInput.disabled = true;
    otpInput.value = "";

    btnVerify.disabled = true;

    showMessage("Password reset cancelled.", "");

}

// ---------- Step 4: Save new SQLite password ----------

async function resetPassword() {

    const password = newPass.value;
    const confirmPassword = newPass2.value;

    if (password.length < 8) {

        showModalMessage(
            "Password must be at least 8 characters.",
            "error"
        );

        return;
    }

    if (password !== confirmPassword) {

        showModalMessage(
            "Passwords do not match.",
            "error"
        );

        return;
    }

    btnReset.disabled = true;

    showModalMessage("Saving your new password...", "");

    try {

        const result = await postJSON("/api/forgot/reset", {

            email: resetEmail,
            token: resetToken,
            password: password

        });

        if (result.ok) {

            resetToken = null;

            showModalMessage(
                "Password changed successfully! Logging you in...",
                "success"
            );

            setTimeout(() => {

                window.location.href = "homepage.html";

            }, 800);

        } else {

            showModalMessage(
                result.data.message || "Could not change the password.",
                "error"
            );

            btnReset.disabled = false;

            if (
                (result.data.message || "").includes("expired")
            ) {
                setTimeout(cancelReset, 1500);
            }
        }

    } catch (error) {

        console.error("Password reset failed:", error);

        showModalMessage(
            "Cannot reach the server. Please try again.",
            "error"
        );

        btnReset.disabled = false;
    }
}

// ---------- Events ----------

btnGenerate.addEventListener("click", generateOtp);

btnVerify.addEventListener("click", verifyOtp);

btnReset.addEventListener("click", resetPassword);

btnCancel.addEventListener("click", cancelReset);

// ---------- Enter key support ----------

emailInput.addEventListener("keydown", (event) => {

    if (event.key === "Enter") {
        generateOtp();
    }

});

otpInput.addEventListener("keydown", (event) => {

    if (event.key === "Enter") {
        verifyOtp();
    }

});

newPass.addEventListener("keydown", (event) => {

    if (event.key === "Enter") {
        newPass2.focus();
    }

});

newPass2.addEventListener("keydown", (event) => {

    if (event.key === "Enter") {
        resetPassword();
    }

});

// ---------- OTP input restriction ----------

otpInput.addEventListener("input", () => {

    otpInput.value = otpInput.value
        .replace(/\D/g, "")
        .slice(0, 6);

});
