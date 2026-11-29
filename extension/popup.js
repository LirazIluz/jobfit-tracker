// The JobFit server that runs on your computer (python manage.py runserver)
const API = "http://127.0.0.1:8000/api";
const MAX_CHARS = 15000;  // a job posting is much shorter - don't send whole huge pages

let pageText = "";
let pageUrl = "";
let analysis = null;

// Runs inside the job page: returns the selected text, or the page text without
// the menus and the application form (their words confused the analysis)
function readPage() {
    const selected = window.getSelection().toString().trim();
    let text = selected;
    if (!text) {
        const copy = document.body.cloneNode(true);
        copy.querySelectorAll("form, nav, header, footer, script, style, noscript, button, select")
            .forEach(node => node.remove());
        // a copy has no layout, so mark the end of each block by hand (otherwise lines stick together)
        copy.querySelectorAll("p, div, li, h1, h2, h3, h4, h5, h6, br, tr, section")
            .forEach(node => node.append("\n"));
        text = copy.textContent.replace(/[ \t]+/g, " ").replace(/\s*\n\s*/g, "\n").trim();
    }
    return { text: text, title: document.title, url: location.href };  // cleaned in the popup
}

// Guess the job title and the company from the page title.
// Lever: "Mobileye - Algorithm Developer Student"
// Greenhouse: "Job Application for Software Student at Augury"
// LinkedIn: "(3) FY27 Intern - Camera Algorithm Intern | Qualcomm | LinkedIn"
function guessTitleAndCompany(pageTitle, url) {
    pageTitle = pageTitle.replace(/^\(\d+\)\s*/, "");  // "(3) " = unread notifications
    const greenhouse = pageTitle.match(/^Job Application for (.+) at (.+)$/i);
    if (greenhouse) return { title: greenhouse[1].trim(), company: greenhouse[2].trim() };
    const host = new URL(url).hostname;
    // "|" separates the parts more surely than "-", which is often inside the job title
    const bars = pageTitle.split(/\s\|\s/).map(p => p.trim()).filter(p => p);
    if (/(^|\.)linkedin\.com$/.test(host) && bars.length >= 2) {
        return { title: bars[0], company: bars[1] === "LinkedIn" ? "" : bars[1] };
    }
    const parts = bars.length >= 2 ? bars : pageTitle.split(/\s[\-–]\s/).map(p => p.trim()).filter(p => p);
    if (/(^|\.)lever\.co$/.test(host) && parts.length >= 2) {
        return { company: parts[0], title: parts.slice(1).join(" - ") };
    }
    return { title: parts[0] || "", company: "" };  // other sites: usually "Title | Company site"
}

// The same LinkedIn job has many links (with tracking); keep one, like the email alerts do
function cleanJobUrl(url) {
    const linkedin = url.match(/linkedin\.com\/(?:comm\/)?jobs\/view\/(\d+)/) ||
        url.match(/linkedin\.com\/jobs\/.*[?&]currentJobId=(\d+)/);
    return linkedin ? `https://www.linkedin.com/jobs/view/${linkedin[1]}/` : url;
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
    pageUrl = cleanJobUrl(page.url);
    const guess = guessTitleAndCompany(page.title, page.url);
    document.getElementById("title").value = guess.title;
    document.getElementById("company").value = guess.company;

    let response;
    try {
        response = await fetch(`${API}/analyze-smart/`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: pageText, url: pageUrl }),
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
    if (data.closed) {
        addParagraph(resultDiv, "⛔ This job no longer accepts applications. " +
            "It was removed from your New jobs list.", "closed");
    }
    const ai = data.source === "ai";
    addParagraph(resultDiv, `${data.fit_score}% fit` + (ai ? " ✨" : ""), "score");
    addParagraph(resultDiv, ai ? "AI analysis" : "Basic analysis (the AI is not available)", "hint");
    addParagraph(resultDiv, `📍 ${data.location || "Unknown"}   💼 ${data.job_type || "Unknown"}`);
    if (data.eligibility && data.eligibility.length) {
        const p = document.createElement("p");
        p.textContent = "Requirements: ";
        for (const check of data.eligibility) {
            const tag = document.createElement("span");
            tag.className = "tag " + (check.ok ? "have" : "missing");
            tag.textContent = (check.ok ? "✓ " : "⚠️ ") + check.text;
            p.appendChild(tag);
        }
        resultDiv.appendChild(p);
    }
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
    const answers = profile.saved_answers || [];
    if (Object.keys(info).length === 0 && answers.length === 0) {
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
            args: [info, answers],
        });
    } catch (err) {
        try {
            injections = await chrome.scripting.executeScript({
                target: { tabId: tab.id },
                func: jobfitFillForm,
                args: [info, answers],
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
