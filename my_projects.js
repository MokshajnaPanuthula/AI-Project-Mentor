
// AI Project Mentor - My Projects page
// Firebase Authentication + Firestore backend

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

// Format Firestore dates or ISO date strings.
function formatDate(value) {
    if (!value) return "";

    const date = new Date(value);

    return isNaN(date.getTime())
        ? ""
        : date.toLocaleString();
}

// Build one project card.
function buildCard(project) {
    const card = document.createElement("div");
    card.className = "project-card";

    const title = document.createElement("h3");
    title.textContent = project.name;

    const info = document.createElement("p");
    info.textContent =
        project.language.toUpperCase() +
        " project · saved " +
        formatDate(project.updated_at);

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

    const shown = allProjects.filter((project) =>
        project.name.toLowerCase().includes(query)
    );

    listBox.textContent = "";

    shown.forEach((project) => {
        listBox.appendChild(buildCard(project));
    });

    if (allProjects.length === 0) {
        setStatus(
            'You have no saved projects yet. Open "Create your own project" and press Ctrl+S to save one.',
            false
        );
    } else if (shown.length === 0) {
        setStatus("No projects match your search.", false);
    } else {
        setStatus("", false);
    }
}

// Search projects.
function searchProjects() {
    renderProjects();
}

// Open project.
function openProject(id) {
    window.location.href =
        "new_project.html?id=" + encodeURIComponent(id);
}

// Delete project.
async function deleteProject(project) {
    const confirmed = await confirmDeleteProject(project.name);

    if (!confirmed) return;

    try {
        const response = await apiFetch(
            PROJECTS_URL + "/" + encodeURIComponent(project.id),
            {
                method: "DELETE"
            }
        );

        if (response.status === 401) {
            window.location.href = "login.html";
            return;
        }

        const data = await response.json();

        if (!response.ok || !data.success) {
            setStatus(
                data.message || "Could not delete the project.",
                true
            );
            return;
        }

        allProjects = allProjects.filter(
            (p) => p.id !== project.id
        );

        renderProjects();

        setStatus("Project deleted successfully.", false);

    } catch (error) {
        console.error("Delete project error:", error);

        setStatus(
            "Cannot reach the server. Please try again.",
            true
        );
    }
}

// Delete confirmation modal.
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

// Load projects from the authenticated user's Firestore collection.
async function loadProjects() {
    const user = await requireLogin();

    if (!user) return;

    try {
        const response = await apiFetch(PROJECTS_URL);

        if (response.status === 401) {
            window.location.href = "login.html";
            return;
        }

        const data = await response.json();

        if (!response.ok || !data.success) {
            setStatus(
                data.message || "Could not load your projects.",
                true
            );
            return;
        }

        allProjects = data.projects || [];

        renderProjects();

    } catch (error) {
        console.error("Load projects error:", error);

        setStatus(
            "Cannot reach the server. Please try again.",
            true
        );
    }
}

loadProjects();
