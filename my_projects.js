// AI Project Mentor - My Projects page
// Shows the projects the logged-in user saved with Ctrl+S.
// Needs auth.js to be loaded first (it provides API_BASE and requireLogin).

const PROJECTS_URL = API_BASE + "/api/projects";

const listBox = document.getElementById("projectList");
const statusBox = document.getElementById("status");
const searchBox = document.getElementById("search");

let allProjects = [];

function setStatus(text, isError) {
    statusBox.textContent = text;
    statusBox.className = isError ? "status error" : "status";
    statusBox.style.display = text ? "block" : "none";
}

// SQLite stores the time in UTC ("2026-11-30 10:15:00"), so convert it to local time
function formatDate(value) {
    const date = new Date(String(value).replace(" ", "T") + "Z");
    return isNaN(date) ? "" : date.toLocaleString();
}

// Builds one project card. textContent is used (not innerHTML), so a project
// name can never be treated as HTML.
function buildCard(project) {
    const card = document.createElement("div");
    card.className = "project-card";

    const title = document.createElement("h3");
    title.textContent = project.name;

    const info = document.createElement("p");
    info.textContent = project.language.toUpperCase() + " project · saved " + formatDate(project.updated_at);

    const openBtn = document.createElement("button");
    openBtn.className = "open-btn";
    openBtn.textContent = "Open Project";
    openBtn.addEventListener("click", () => openProject(project.id));

    const deleteBtn = document.createElement("button");
    deleteBtn.className = "delete-btn";
    deleteBtn.textContent = "Delete";
    deleteBtn.addEventListener("click", () => deleteProject(project));

    card.append(title, info, openBtn, deleteBtn);
    return card;
}

function renderProjects() {
    const query = searchBox.value.trim().toLowerCase();
    const shown = allProjects.filter((p) => p.name.toLowerCase().includes(query));

    listBox.textContent = "";
    shown.forEach((project) => listBox.appendChild(buildCard(project)));

    if (allProjects.length === 0) {
        setStatus("You have no saved projects yet. Open \"Create your own project\" and press Ctrl+S to save one.", false);
    } else if (shown.length === 0) {
        setStatus("No projects match your search.", false);
    } else {
        setStatus("", false);
    }
}

// Called by the search box (oninput in the HTML)
function searchProjects() {
    renderProjects();
}

function openProject(id) {
    window.location.href = "new_project.html?id=" + encodeURIComponent(id);
}

async function deleteProject(project) {

    const confirmed = await confirmDeleteProject(project.name);

    if (!confirmed) return;

    try {
        const response = await fetch(PROJECTS_URL + "/" + project.id, {
            method: "DELETE",
            credentials: "include",
        });

        if (response.status === 401) {
            window.location.href = "login.html";
            return;
        }

        const data = await response.json();

        if (!response.ok || !data.success) {
            setStatus(data.message || "Could not delete the project.", true);
            return;
        }

        allProjects = allProjects.filter((p) => p.id !== project.id);
        renderProjects();

        setStatus("Project deleted successfully.", false);

    } catch (error) {
        setStatus("Cannot reach the server. Is app.py running?", true);
    }
}
function confirmDeleteProject(projectName) {
    return new Promise((resolve) => {

        const modal = document.getElementById("deleteModal");
        const nameText = document.getElementById("deleteProjectName");
        const confirmBtn = document.getElementById("confirmDeleteBtn");
        const cancelBtn = document.getElementById("cancelDeleteBtn");

        nameText.textContent = projectName;

        modal.classList.add("active");

        function closeModal(value) {
            modal.classList.remove("active");

            confirmBtn.removeEventListener("click", handleConfirm);
            cancelBtn.removeEventListener("click", handleCancel);

            resolve(value);
        }

        function handleConfirm() {
            closeModal(true);
        }

        function handleCancel() {
            closeModal(false);
        }

        confirmBtn.addEventListener("click", handleConfirm);
        cancelBtn.addEventListener("click", handleCancel);
    });
}

async function loadProjects() {
    await requireLogin(); // sends logged-out visitors to the login page

    try {
        const response = await fetch(PROJECTS_URL, { credentials: "include" });
        if (response.status === 401) {
            window.location.href = "login.html";
            return;
        }
        const data = await response.json();
        if (!response.ok || !data.success) {
            setStatus(data.message || "Could not load your projects.", true);
            return;
        }
        allProjects = data.projects;
        renderProjects();
    } catch (error) {
        setStatus("Cannot reach the server. Is app.py running?", true);
    }
}

loadProjects();
