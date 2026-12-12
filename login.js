// AI Project Mentor - Login page
// IMPORTANT: open this site at http://127.0.0.1:5500 (not "localhost"),
// so the login cookie is sent to the backend at http://127.0.0.1:5000.

const API_URL = "https://ai-project-mentor-x2tv.onrender.com";

const form = document.getElementById("loginForm");
const emailInput = document.getElementById("email");
const passInput = document.getElementById("pass");
const loginBtn = document.getElementById("btnlgn");
const message = document.getElementById("message");

function showMessage(text, type) {
    message.textContent = text;     // textContent keeps messages safe from HTML injection
    message.className = type || "";
}

form.addEventListener("submit", async (event) => {
    event.preventDefault(); // stop the browser from reloading the page

    const email = emailInput.value.trim();
    const password = passInput.value;

    if (!email || !password) {
        showMessage("Please enter your email and password.", "error");
        return;
    }

    loginBtn.disabled = true;
    showMessage("Logging in...", "");

    try {
        const response = await fetch(API_BASE + "/api/login", {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email: email, password: password }),
        });
        const data = await response.json();

        if (response.ok && data.success) {
            showMessage("Login successful! Redirecting...", "success");
            window.location.href = "homepage.html";
        } else {
            showMessage(data.message || "Login failed.", "error");
            loginBtn.disabled = false;
        }
    } catch (error) {
        showMessage("Cannot reach the server. Is app.py running?", "error");
        loginBtn.disabled = false;
    }
});

