// AI Project Mentor - New Project page
// - Run / Debug / Run & Debug buttons talk to the Flask backend.
// - The program runs live: you type its input right inside the terminal.
// - Ctrl+S saves the project under a name chosen by the user.
// Needs auth.js to be loaded first (it provides API_BASE and requireLogin).

const RUN_URL = API_BASE + "/run";
const RUN_SESSION_URL = API_BASE + "/api/run";
const PROJECTS_URL = API_BASE + "/api/projects";

const editor = document.getElementById("codeEditor");
const terminal = document.getElementById("terminalOutput");
const runBtn = document.getElementById("runBtn");
const debugBtn = document.getElementById("debugBtn");
const runDebugBtn = document.getElementById("runDebugBtn");
const stopBtn = document.getElementById("stopBtn");
const allButtons = [runBtn, debugBtn, runDebugBtn];

// Which project is open right now (null = not saved yet)
let currentProjectId = null;
let currentProjectName = "";
let isSaving = false;

// The program that is running right now: { id, stopped }
let activeRun = null;
let liveBox = null;     // the area where program output and typed input appear
let liveInput = null;   // the text box where the user types input

// ---------- Login check ----------

requireLogin().then(() => loadProjectFromUrl());

function goToLogin() {
    window.location.href = "login.html";
}

// ---------- Small pop-up message (toast) ----------

function showToast(text, type) {
    const colors = { success: "#2e7d32", error: "#c62828", warn: "#ef6c00" };
    const toast = document.createElement("div");
    toast.textContent = text; // textContent keeps names safe from HTML injection
    toast.style.cssText =
        "position:fixed; right:20px; bottom:20px; z-index:1000; padding:12px 18px;" +
        "border-radius:6px; color:white; font-family:Arial,sans-serif; font-size:14px;" +
        "box-shadow:0 2px 8px rgba(0,0,0,0.4); max-width:320px;" +
        "background:" + (colors[type] || "#333");
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
}

// ---------- Terminal helpers ----------

function clearTerminal() {
    terminal.textContent = "";
    liveBox = null;
    liveInput = null;
}

function scrollTerminal() {
    terminal.scrollTop = terminal.scrollHeight;
}

// Adds a block of text to the terminal. textContent is used (not innerHTML)
// so code or output can never be treated as HTML.
function addText(text, color) {
    const pre = document.createElement("pre");
    pre.style.margin = "0 0 10px 0";
    pre.style.whiteSpace = "pre-wrap";
    pre.style.fontFamily = "inherit";
    pre.style.color = color || "#ddd";
    pre.textContent = text;
    terminal.appendChild(pre);
}

function setButtonsDisabled(disabled) {
    allButtons.forEach((btn) => (btn.disabled = disabled));
}

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

// ---------- Live terminal (program output + typed input) ----------

// Creates the output area with a text box at the end. The box sits right
// after the program's last text, so a prompt like "Enter a number: " and
// the user's typing share one line, just like a real terminal.
function startLiveTerminal() {
    liveBox = document.createElement("div");
    liveBox.style.cssText = "white-space: pre-wrap; word-break: break-word; margin: 0;";

    liveInput = document.createElement("input");
    liveInput.type = "text";
    liveInput.setAttribute("autocomplete", "off");
    liveInput.setAttribute("spellcheck", "false");
    liveInput.setAttribute("aria-label", "Program input");
    liveInput.style.cssText =
        "background: transparent; border: none; outline: none; color: #fff;" +
        "font: inherit; width: 70%; min-width: 10ch; padding: 0; margin: 0; caret-color: #fff;";
    liveInput.addEventListener("keydown", onLiveInputKey);

    liveBox.appendChild(liveInput);
    terminal.appendChild(liveBox);
    liveInput.focus();
}

// Puts text into the output area, just before the input box
function appendChunk(text, color) {
    if (!liveBox) return;
    const span = document.createElement("span");
    span.style.color = color || "#ddd";
    span.textContent = text;
    liveBox.insertBefore(span, liveInput);
}

function onLiveInputKey(event) {
    // Enter: send the typed line to the program
    if (event.key === "Enter") {
        event.preventDefault();
        const text = liveInput.value;
        liveInput.value = "";
        appendChunk(text + "\n", "#ffffff"); // show what the user typed
        scrollTerminal();
        sendInput(text);
        return;
    }
    // Ctrl+C: stop the program (only when no text is selected, so copying still works)
    if (event.ctrlKey && event.key.toLowerCase() === "c" && liveInput.selectionStart === liveInput.selectionEnd) {
        event.preventDefault();
        stopRun();
    }
}

// Clicking anywhere in the terminal puts the cursor in the input box
terminal.addEventListener("click", () => {
    if (liveInput && !String(window.getSelection()).length) liveInput.focus();
});

// =====================================================
// JDOODLE WEBSOCKET COMPILER
// =====================================================

const JDOODLE_SOCKET_URL = "https://api.jdoodle.com/v1/stomp";
const JDOODLE_EXECUTE_URL = "/app/execute-ws-api-token";
const JDOODLE_OUTPUT_QUEUE = "/user/queue/execute-i";

let jdoodleClient = null;
let jdoodleToken = null;
let isConnecting = false;

// ---------- Safe JDoodle disconnection ----------

function disconnectJdoodle() {

    const client = jdoodleClient;

    // Clear references first to prevent reuse
    jdoodleClient = null;
    jdoodleToken = null;


    if (client) {

        try {

            client.disconnect();

        } catch (error) {

            console.error("JDoodle disconnect error:", error);

        }

    }

}
// ---------- Get authentication token ----------

async function getJdoodleToken() {

    const response = await fetch(
        API_BASE + "/api/compiler/token",
        {
            method: "POST",
            credentials: "include"
        }
    );

    if (response.status === 401) {
        goToLogin();
        throw new Error("Please log in again.");
    }

    const data = await response.json();

    if (!response.ok || !data.success || !data.token) {
        throw new Error(
            data.message || "Could not authenticate with JDoodle."
        );
    }

    return data.token;
}


// ---------- Send interactive input ----------

async function sendInput(text) {

    if (!jdoodleClient || !jdoodleToken) {
        return;
    }

    try {

        jdoodleClient.send(
            JDOODLE_EXECUTE_URL,
            text + "\n",
            {
                message_type: "input",
                token: jdoodleToken
            }
        );

    } catch (error) {

        appendChunk(
            "\nUnable to send input.\n",
            "#ff6b6b"
        );

    }
}

// ---------- Receive JDoodle output ----------

function handleJdoodleMessage(message, run) {

    if (activeRun !== run || run.stopped) {
        return;
    }

    const status = Number(message.headers.statusCode);

    // Execution started
    if (status === 201) {

        appendChunk(
            "Program started.\n",
            "#4caf50"
        );

        return;
    }

    // Execution finished
    if (status === 204) {
    if (message.body) {
        appendChunk(message.body + "\n");
    }
    return;
}

if (status === 410) {
    finishRun(run, null, "Program execution ended.");
    return;
}
    // Other output or errors
    if (message.body) {

        appendChunk(
            message.body,
            status === 400 ||
            status === 401 ||
            status === 429 ||
            status >= 500
                ? "#ff6b6b"
                : "#ddd"
        );

        scrollTerminal();

    }

}


// ---------- Connect and execute ----------

async function sendToBackend(mode) {

    if (isConnecting) {
    showToast("Please wait. Compiler is connecting...", "warn");
    return;
}

    const code = editor.value;

    if (activeRun) {
        await stopRun();
    }

    clearTerminal();

    if (!code.trim()) {

        addText(
            "Please write some code first.",
            "#f0ad4e"
        );

        return;
    }

    if (
        typeof SockJS === "undefined" ||
        typeof webstomp === "undefined"
    ) {

        addText(
            "JDoodle libraries are not loaded. Check new_project.html.",
            "#ff6b6b"
        );

        return;
    }

    setButtonsDisabled(true);
    isConnecting = true;

    addText(
        "Connecting to JDoodle...",
        "#999"
    );

    try {

        // Step 1: Get token from Flask

        jdoodleToken = await getJdoodleToken();

        clearTerminal();

        addText(
            "Connecting to compiler...",
            "#999"
        );

        // Step 2: Create SockJS + STOMP connection

        const socket = new SockJS(
            JDOODLE_SOCKET_URL
        );

        jdoodleClient = webstomp.over(
            socket,
            {
                heartbeat: false
            }
        );

        // Step 3: Connect

        jdoodleClient.connect(

            {},

            () => {

                const run = {
                    stopped: false
                };

                activeRun = run;

                isConnecting = false;

                clearTerminal();

                startLiveTerminal();

                // Step 4: Subscribe to output

                jdoodleClient.subscribe(
                    JDOODLE_OUTPUT_QUEUE,

                    (message) => {

                        handleJdoodleMessage(
                            message,
                            run
                        );

                    }
                );

                // Step 5: Execute C program

                const payload = {
                    script: code,
                    language: "c",
                    versionIndex: 0
                };

                jdoodleClient.send(

                    JDOODLE_EXECUTE_URL,

                    JSON.stringify(payload),

                    {
                        message_type: "execute",
                        token: jdoodleToken
                    }

                );

                showToast(
                    "Connected to JDoodle!",
                    "success"
                );
                stopBtn.disabled = false;



            },

            (error) => {

                isConnecting = false;
                console.error(
                    "JDoodle connection error:",
                    error
                );

                clearTerminal();

                addText(
                    "Could not connect to JDoodle.\nCheck your internet connection and try again.",
                    "#ff6b6b"
                );

                jdoodleClient = null;
                jdoodleToken = null;

            }

        );

    } catch (error) {

        clearTerminal();
        isConnecting = false;

        addText(
            error.message || "Compiler connection failed.",
            "#ff6b6b"
        );

        jdoodleClient = null;
        jdoodleToken = null;

        setButtonsDisabled(false);

    }

}

async function stopRun() {

    if (!activeRun) return;

    const run = activeRun;

    // Prevent additional output from the old execution
    run.stopped = true;

    // Display Ctrl+C in terminal
    appendChunk("^C\n", "#f0ad4e");

    // Finish execution and clean up connection
    finishRun(run, null, "Execution stopped.");

}
// Ends the live area: removes the input box and prints how the program finished
function finishRun(run, exitCode, note) {
    if (activeRun !== run) return;

    if (liveInput) {
        liveInput.remove();
        liveInput = null;
    }

    if (
        liveBox &&
        liveBox.lastChild &&
        !liveBox.lastChild.textContent.endsWith("\n")
    ) {
        appendChunk("\n");
    }

    if (note) {
        appendChunk(note + "\n", "#ff6b6b");
    } else if (exitCode !== null && exitCode !== undefined) {
        appendChunk(
            "Program exited with code " + exitCode + "\n",
            exitCode === 0 ? "#4caf50" : "#ff6b6b"
        );
    }

    scrollTerminal();
    activeRun = null;
    isConnecting = false;
    setButtonsDisabled(false);
    disconnectJdoodle();
}

// Asks the backend for new output again and again until the program ends
async function pollRun(run) {
    let since = 0;
    while (!run.stopped) {
        try {
            const response = await fetch(RUN_SESSION_URL + "/" + run.id + "?since=" + since, {
                credentials: "include",
            });
            if (response.status === 401) {
                goToLogin();
                return;
            }
            if (response.status === 404) {
                finishRun(run, null, "The program session has ended.");
                return;
            }
            const data = await response.json();
            if (run.stopped) return;

            data.chunks.forEach((chunk) => {
                appendChunk(chunk.text, chunk.stream === "err" ? "#ff6b6b" : "#ddd");
            });
            since = data.next;
            if (data.chunks.length) scrollTerminal();

            if (data.finished) {
                finishRun(run, data.exit_code);
                return;
            }
        } catch (error) {
            finishRun(run, null, "Lost connection to the backend. Is app.py running?");
            return;
        }
        await sleep(120);
    }
}

// ---------- Run / Debug ----------

// mode: "run" | "check" | "run_check"

function showResult(data, mode) {
    // Compile errors
    if (data.stage === "compile" && !data.success) {
        addText("Compilation failed:", "#ff6b6b");
        addText(data.errors, "#ff6b6b");
        return;
    }

    // Problems with the request itself (empty code, server busy, etc.)
    if (data.stage === "request") {
        addText(data.errors, "#ff6b6b");
        return;
    }

    // Warnings (from Debug and Run & Debug)
    if (data.warnings) {
        addText("Warnings:", "#f0ad4e");
        addText(data.warnings, "#f0ad4e");
    }

    // Debug button: compile check only
    if (mode === "check") {
        addText(data.message || "Check finished.", "#4caf50");
        return;
    }

    // Run: the program is now running, so open the live terminal
    if (data.session_id) {
        const run = { id: data.session_id, stopped: false };
        activeRun = run;
        startLiveTerminal();
        pollRun(run);
    }
}

// ---------- Save project (Ctrl+S) ----------

function setCurrentProject(id, name) {
    currentProjectId = id;
    currentProjectName = name;
    document.title = name + " - project workspace";
}

function askProjectName() {
    return new Promise((resolve) => {
        const modal = document.getElementById("saveModal");
        const input = document.getElementById("projectNameInput");
        const saveBtn = document.getElementById("confirmSaveBtn");
        const cancelBtn = document.getElementById("cancelSaveBtn");
        const message = document.getElementById("saveModalMessage");

        input.value = "My Project";
        message.textContent = "";

        modal.classList.add("active");
        input.focus();
        input.select();

        function closeModal(value) {
            modal.classList.remove("active");

            saveBtn.removeEventListener("click", handleSave);
            cancelBtn.removeEventListener("click", handleCancel);

            resolve(value);
        }

        function handleSave() {
            const name = input.value.trim();

            if (!name) {
                message.textContent = "Project name cannot be empty.";
                return;
            }

            if (name.length > 100) {
                message.textContent = "Project name cannot exceed 100 characters.";
                return;
            }

            closeModal(name);
        }

        function handleCancel() {
            closeModal(null);
        }

        saveBtn.addEventListener("click", handleSave);
        cancelBtn.addEventListener("click", handleCancel);
    });
}

// Saves new code into a project that already exists.
async function updateProject(projectId, code) {
    const response = await fetch(PROJECTS_URL + "/" + projectId, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: code }),
    });
    if (response.status === 401) {
        goToLogin();
        return null;
    }
    const data = await response.json();
    if (!response.ok || !data.success) {
        showToast(data.message || "Could not save the project.", "error");
        return null;
    }
    setCurrentProject(data.project.id, data.project.name);
    showToast('Saved "' + data.project.name + '"', "success");
    return data.project;
}

// Saves the code as a brand-new project with the name the user typed.
async function createProject(name, code) {
    const response = await fetch(PROJECTS_URL, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name, code: code, language: "c" }),
    });
    if (response.status === 401) {
        goToLogin();
        return;
    }
    const data = await response.json();

    if (response.status === 409 && data.existing_id) {
        // Same name already used: ask before replacing
        const replace = window.confirm(
            'A project named "' + name + '" already exists.\nReplace it with this code?'
        );
        if (replace) {
            await updateProject(data.existing_id, code);
        }
        return;
    }
    if (!response.ok || !data.success) {
        showToast(data.message || "Could not save the project.", "error");
        return;
    }
    setCurrentProject(data.project.id, data.project.name);
    showToast('Saved "' + data.project.name + '"', "success");
}

async function saveProject() {
    if (isSaving) return;

    const code = editor.value;
    if (!code.trim()) {
        showToast("Nothing to save: the editor is empty.", "warn");
        return;
    }

    isSaving = true;
    try {
        if (currentProjectId === null) {
            const name = await askProjectName(); // first save: ask for a name
            if (name === null) return;
            await createProject(name, code);
        } else {
            await updateProject(currentProjectId, code); // already named: just save
        }
    } catch (error) {
        showToast("Cannot reach the backend. Is app.py running?", "error");
    } finally {
        isSaving = false;
    }
}

// ---------- Open a saved project (new_project.html?id=3) ----------

async function loadProjectFromUrl() {
    const id = new URLSearchParams(window.location.search).get("id");
    if (!id || !/^\d+$/.test(id)) return;

    try {
        const response = await fetch(PROJECTS_URL + "/" + id, { credentials: "include" });
        if (response.status === 401) {
            goToLogin();
            return;
        }
        const data = await response.json();
        if (!response.ok || !data.success) {
            showToast(data.message || "Could not open the project.", "error");
            return;
        }
        editor.value = data.project.code;
        setCurrentProject(data.project.id, data.project.name);
        showToast('Opened "' + data.project.name + '"', "success");
    } catch (error) {
        showToast("Cannot reach the backend. Is app.py running?", "error");
    }
}

// ---------- Events ----------

runBtn.addEventListener("click", () => sendToBackend("run"));
debugBtn.addEventListener("click", () => sendToBackend("check"));
runDebugBtn.addEventListener("click", () => sendToBackend("run_check"));
stopBtn.addEventListener("click", stopRun);
document.getElementById("saveBtn").addEventListener("click", saveProject);

// Ctrl+S (or Cmd+S on Mac) saves the project instead of the browser's "Save page" window
document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        saveProject();
    }
});

// Allow the Tab key inside the editor (inserts 4 spaces instead of leaving the box)
editor.addEventListener("keydown", (event) => {
    if (event.key === "Tab") {
        event.preventDefault();
        const start = editor.selectionStart;
        const end = editor.selectionEnd;
        editor.value = editor.value.substring(0, start) + "    " + editor.value.substring(end);
        editor.selectionStart = editor.selectionEnd = start + 4;
    }
});
