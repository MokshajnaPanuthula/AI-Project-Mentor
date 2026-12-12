// AI Project Mentor - Create account page
// IMPORTANT: open this site at http://127.0.0.1:5500 (not "localhost"),
// so the login cookie is sent to the backend at http://127.0.0.1:5000.

const API_URL = "https://ai-project-mentor-x2tv.onrender.com";

const form = document.getElementById("signupForm");
const nameInput = document.getElementById("name");
const emailInput = document.getElementById("email");
const passInput = document.getElementById("pass");
const pass1Input = document.getElementById("pass1");
const signupBtn = document.getElementById("btnSignup");
const message = document.getElementById("message");

function showMessage(text, type) {
    message.textContent = text;   // textContent keeps messages safe from HTML injection
    message.className = type || "";
}

form.addEventListener("submit", async (event) => {
    event.preventDefault(); // stop the browser from reloading the page

    const name = nameInput.value.trim();
    const email = emailInput.value.trim();
    const password = passInput.value;
    const confirmPassword = pass1Input.value;

    // Checks in the browser first (the backend checks again for safety)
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

    try {
        const response = await fetch(API_URL + "/api/register", {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: name, email: email, password: password }),
        });
        const data = await response.json();

        if (response.ok && data.success) {
            showMessage("Account created! Redirecting...", "success");
            // The backend logs the new user in automatically
            window.location.href = "homepage.html";
        } else {
            showMessage(data.message || "Could not create the account.", "error");
            signupBtn.disabled = false;
        }
    } catch (error) {
        showMessage("Cannot reach the server. Is app.py running?", "error");
        signupBtn.disabled = false;
    }
});
