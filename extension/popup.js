// The JobFit server that runs on your computer (python manage.py runserver)
const API = "http://127.0.0.1:8000/api";
const MAX_CHARS = 15000;  // a job posting is much shorter - don't send whole huge pages

let pageText = "";
let pageUrl = "";
let analysis = null;

// Runs inside the job page: returns the selected text, or all the visible text
function readPage() {
    const selected = window.getSelection().toString().trim();
    return {
        text: selected || document.body.innerText,
        title: document.title,
        url: location.href,
    };
}

function addParagraph(parent, text, className) {
    const p = document.createElement("p");
    p.textContent = text;  // textContent, never innerHTML: page text is shown as plain text
    if (className) p.className = className;
    parent.appendChild(p);
}

function addTags(parent, label, skills, missing, haveClass) {
    const p = document.createElement("p");
    p.textContent = label + " ";
    for (const skill of skills) {
        const tag = document.createElement("span");
        tag.className = "tag " + ((missing || []).includes(skill) ? "missing" : haveClass);
        tag.textContent = skill;
        p.appendChild(tag);
    }
    if (skills.length === 0) p.appendChild(document.createTextNode("-"));
    parent.appendChild(p);
}

async function analyzeCurrentPage() {
    const resultDiv = document.getElementById("result");
    resultDiv.textContent = "Analyzing this page...";
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });

    let page;
    try {
        const [injection] = await chrome.scripting.executeScript({
            target: { tabId: tab.id },
            func: readPage,
        });
        page = injection.result;
    } catch (err) {
        resultDiv.textContent = "Can't read this page (for example, Chrome's own pages).";
        return;
    }

    pageText = page.text.slice(0, MAX_CHARS);
    pageUrl = page.url;
    document.getElementById("title").value = page.title.split(/[|\-–]/)[0].trim();

    let response;
    try {
        response = await fetch(`${API}/analyze-smart/`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: pageText }),
        });
    } catch (err) {
        resultDiv.textContent = "Can't reach JobFit. Is the server running? (python manage.py runserver)";
        return;
    }
    const data = await response.json();
    if (!response.ok) {
        resultDiv.textContent = `Error: ${data.error}`;
        return;
    }

    analysis = data;
    resultDiv.textContent = "";
    const ai = data.source === "ai";
    addParagraph(resultDiv, `${data.fit_score}% fit` + (ai ? " ✨" : ""), "score");
    addParagraph(resultDiv, ai ? "AI analysis" : "Basic analysis (the AI is not available)", "hint");
    addParagraph(resultDiv, `📍 ${data.location || "Unknown"}   💼 ${data.job_type || "Unknown"}`);
    addTags(resultDiv, "Required:", data.required_skills || [], data.skills_missing, "have");
    if (ai) addTags(resultDiv, "Nice to have:", data.nice_to_have || [], data.nice_missing, "nice");
    if (data.summary) addParagraph(resultDiv, data.summary, "hint");
    document.getElementById("save-box").hidden = false;
}

document.getElementById("save-btn").addEventListener("click", async () => {
    const job = {
        company: document.getElementById("company").value,
        title: document.getElementById("title").value,
        description: pageText,
        fit_score: analysis.fit_score,
    };
    if (pageUrl.startsWith("https://") && pageUrl.length <= 200) job.url = pageUrl;
    if (analysis.location) job.location = analysis.location;
    if (["STUDENT", "INTERNSHIP", "PART_TIME", "FULL_TIME"].includes(analysis.job_type)) {
        job.job_type = analysis.job_type;
    }

    const response = await fetch(`${API}/jobs/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(job),
    });
    const data = await response.json();
    document.getElementById("save-message").textContent = response.ok
        ? "Saved! ✅"
        : "Error: " + Object.values(data).flat().join(" ");
});

// ---------- fill an application form ----------
async function fillApplicationForm() {
    const resultDiv = document.getElementById("result");
    document.getElementById("save-box").hidden = true;

    let profile;
    try {
        const response = await fetch(`${API}/profile/`);
        profile = await response.json();
    } catch (err) {
        resultDiv.textContent = "Can't reach JobFit. Is the server running? (start.bat)";
        return;
    }
    const info = profile.application_info || {};
    if (Object.keys(info).length === 0) {
        resultDiv.textContent = "First add your details in JobFit → My profile → \"Details for application forms\".";
        return;
    }

    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    let injections;
    try {
        // allFrames: many company sites show the Greenhouse/Lever form inside a frame
        injections = await chrome.scripting.executeScript({
            target: { tabId: tab.id, allFrames: true },
            func: jobfitFillForm,   // from fill.js
            args: [info],
        });
    } catch (err) {
        try {
            injections = await chrome.scripting.executeScript({
                target: { tabId: tab.id },
                func: jobfitFillForm,
                args: [info],
            });
        } catch (err2) {
            resultDiv.textContent = "Can't fill this page (for example, Chrome's own pages).";
            return;
        }
    }

    const filled = injections.flatMap(injection => injection.result || []);
    resultDiv.textContent = "";
    if (filled.length === 0) {
        addParagraph(resultDiv, "Didn't find empty fields that I recognize on this page. " +
            "Are you on the application form? (Sometimes you need to click \"Apply\" first.)");
        return;
    }
    addParagraph(resultDiv, `✅ Filled ${filled.length} fields: ${filled.join(", ")}.`);
    addParagraph(resultDiv, "Now check every field, upload your tailored CV, answer the other questions " +
        "yourself and click Submit.", "hint");
}

document.getElementById("analyze-btn").addEventListener("click", analyzeCurrentPage);
document.getElementById("fill-btn").addEventListener("click", fillApplicationForm);
