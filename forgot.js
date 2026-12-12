// AI Project Mentor - Forgot password page
// Steps: 1) email -> OTP  2) verify OTP  3) new password dialog -> logged in -> home page
// IMPORTANT: open this site at http://127.0.0.1:5500 (not "localhost"),
// so the login cookie is sent to the backend at http://127.0.0.1:5000.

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

// The reset token lives only in this variable (never in browser storage)
let resetToken = null;
let resetEmail = "";
let cooldownTimer = null;

// ---------- Messages (textContent keeps text safe from HTML injection) ----------

function showMessage(text, type) {
    message.textContent = text;
    message.className = type || "";
}

function showModalMessage(text, type) {
    modalMessage.textContent = text;
    modalMessage.className = type || "";
}

// ---------- Helper to call the backend ----------

async function postJSON(path, body) {
    const response = await fetch(API_BASE + path, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await response.json();
    return { ok: response.ok && data.success, data: data };
}

// ---------- Step 1: Generate OTP ----------

function startCooldown() {
    let left = RESEND_SECONDS;
    btnGenerate.disabled = true;
    btnGenerate.textContent = "Resend OTP (" + left + "s)";
    clearInterval(cooldownTimer);
    cooldownTimer = setInterval(() => {
        left -= 1;
        if (left <= 0) {
            clearInterval(cooldownTimer);
            btnGenerate.disabled = false;
            btnGenerate.textContent = "Resend OTP";
        } else {
            btnGenerate.textContent = "Resend OTP (" + left + "s)";
        }
    }, 1000);
}

async function generateOtp() {
    const email = emailInput.value.trim();
    if (!email || !emailInput.checkValidity()) {
        showMessage("Please enter a valid email address.", "error");
        return;
    }

    btnGenerate.disabled = true;
    showMessage("Sending OTP...", "");

    try {
        const result = await postJSON("/api/forgot/request", { email: email });
        if (result.ok) {
            showMessage(result.data.message, "success");
            resetEmail = email.toLowerCase();
            emailInput.readOnly = true;      // the OTP belongs to this email
            otpInput.disabled = false;
            btnVerify.disabled = false;
            otpInput.focus();
            startCooldown();
        } else {
            showMessage(result.data.message || "Could not send the OTP.", "error");
            btnGenerate.disabled = false;
        }
    } catch (error) {
        showMessage("Cannot reach the server. Is app.py running?", "error");
        btnGenerate.disabled = false;
    }
}

// ---------- Step 2: Verify OTP ----------

async function verifyOtp() {
    const otp = otpInput.value.trim();
    if (!/^\d{6}$/.test(otp)) {
        showMessage("Please enter the 6-digit OTP.", "error");
        return;
    }

    btnVerify.disabled = true;
    showMessage("Checking OTP...", "");

    try {
        const result = await postJSON("/api/forgot/verify", { email: resetEmail, otp: otp });
        if (result.ok) {
            resetToken = result.data.reset_token;
            otpInput.value = "";
            showMessage("OTP verified.", "success");
            openModal();
        } else {
            showMessage(result.data.message || "Invalid OTP.", "error");
        }
    } catch (error) {
        showMessage("Cannot reach the server. Is app.py running?", "error");
    } finally {
        btnVerify.disabled = false;
    }
}

// ---------- Step 3: New password dialog ----------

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

// Cancel: forget the token and go back to the start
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

async function resetPassword() {
    const password = newPass.value;
    const confirmPassword = newPass2.value;

    if (password.length < 8) {
        showModalMessage("Password must be at least 8 characters.", "error");
        return;
    }
    if (password !== confirmPassword) {
        showModalMessage("Passwords do not match.", "error");
        return;
    }

    btnReset.disabled = true;
    showModalMessage("Saving...", "");

    try {
        const result = await postJSON("/api/forgot/reset", {
            email: resetEmail,
            token: resetToken,
            password: password,
        });
        if (result.ok) {
            resetToken = null;
            showModalMessage("Password changed! Logging you in...", "success");
            // The backend has already logged the user in
            setTimeout(() => {
                window.location.href = "homepage.html";
            }, 800);
        } else {
            showModalMessage(result.data.message || "Could not change the password.", "error");
            btnReset.disabled = false;
            if ((result.data.message || "").includes("expired")) {
                // token expired: the user must start again
                setTimeout(cancelReset, 1500);
            }
        }
    } catch (error) {
        showModalMessage("Cannot reach the server. Is app.py running?", "error");
        btnReset.disabled = false;
    }
}

// ---------- Events ----------

btnGenerate.addEventListener("click", generateOtp);
btnVerify.addEventListener("click", verifyOtp);
btnReset.addEventListener("click", resetPassword);
btnCancel.addEventListener("click", cancelReset);

// Pressing Enter works like clicking the button
emailInput.addEventListener("keydown", (e) => { if (e.key === "Enter") generateOtp(); });
otpInput.addEventListener("keydown", (e) => { if (e.key === "Enter") verifyOtp(); });
newPass.addEventListener("keydown", (e) => { if (e.key === "Enter") newPass2.focus(); });
newPass2.addEventListener("keydown", (e) => { if (e.key === "Enter") resetPassword(); });

// Only digits in the OTP box
otpInput.addEventListener("input", () => {
    otpInput.value = otpInput.value.replace(/\D/g, "").slice(0, 6);
});
