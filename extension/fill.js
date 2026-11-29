// Fills an application form with the details from "My profile" in JobFit.
// This function runs INSIDE the job site's page (chrome.scripting.executeScript),
// so it must not use anything from outside it.
// It only fills EMPTY text fields it recognizes and never clicks "Submit" -
// the user checks the form, uploads the CV and submits it herself.
function jobfitFillForm(info) {
    const values = Object.assign({}, info, {
        full_name: [info.first_name, info.last_name].filter(Boolean).join(" "),
    });

    // The first rule that matches a field wins, so the specific ones come first
    // (e.g. "first name" before "name", "email address" before "address").
    const RULES = [
        ["first_name", /first.?name|given.?name|fname|שם פרטי/],
        ["last_name", /last.?name|family.?name|surname|lname|שם משפחה/],
        ["full_name", /full.?name|^name$|your name|candidate.?name|שם מלא/],
        ["email", /e-?mail|אימייל|דוא"?ל|מייל/],
        ["phone", /phone|mobile|^cell|טלפון|נייד/],
        ["linkedin", /linkedin/],
        ["github", /github/],
        ["portfolio", /portfolio|website|personal.?site/],
        ["university", /university|school|college|institution|אוניברסיט|מוסד לימוד/],
        ["degree", /degree|field.?of.?study|major|תואר/],
        ["graduation", /graduat|expected.?(end|finish|completion)|סיום/],
        ["gpa", /gpa|grade.?point|average|ממוצע/],
        ["availability", /availab|days.?(a|per).?week|hours.?(a|per).?week|זמינות/],
        ["city", /^city$|city of residence|current.?city|current.?location|^location$|where do you live|עיר מגורים|^עיר$/],
    ];

    const LABELS = {
        first_name: "First name", last_name: "Last name", full_name: "Full name", email: "Email",
        phone: "Phone", linkedin: "LinkedIn", github: "GitHub", portfolio: "Website",
        university: "University", degree: "Degree", graduation: "Graduation", gpa: "GPA",
        availability: "Availability", city: "City",
    };

    // Everything that describes a field: its name, id, placeholder, aria-label and label text
    function describe(field) {
        const parts = [field.name, field.id, field.placeholder, field.getAttribute("aria-label"),
                       field.getAttribute("autocomplete")];
        for (const label of field.labels || []) parts.push(label.textContent);
        const labelledBy = field.getAttribute("aria-labelledby");
        if (labelledBy) {
            for (const id of labelledBy.split(" ")) {
                const node = document.getElementById(id);
                if (node) parts.push(node.textContent);
            }
        }
        // Lever and others put the question text in an element next to the field
        // (only when that question has a single field, so it surely belongs to this one)
        const question = field.closest(".application-question, .field, li");
        if (question && question.querySelectorAll("input, textarea, select").length === 1) {
            const questionLabel = question.querySelector("label, .application-label");
            if (questionLabel) parts.push(questionLabel.textContent);
        }
        return parts.filter(Boolean).map(p => p.toLowerCase().replace(/[*:]/g, "").trim());
    }

    function whatIs(field) {
        const parts = describe(field);
        for (const [key, pattern] of RULES) {
            if (parts.some(part => pattern.test(part))) return key;
        }
        return null;
    }

    // Sites built with React ignore a plain "field.value = x", so the value is set
    // the way the browser does it, and the site is told about the change.
    function setValue(field, value) {
        const prototype = field instanceof HTMLTextAreaElement
            ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(prototype, "value").set.call(field, value);
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.dispatchEvent(new Event("change", { bubbles: true }));
    }

    const TEXT_TYPES = ["text", "email", "tel", "url", "search", ""];
    const filled = [];
    for (const field of document.querySelectorAll("input, textarea")) {
        const isText = field instanceof HTMLTextAreaElement || TEXT_TYPES.includes(field.type);
        const visible = field.getClientRects().length > 0;
        if (!isText || !visible || field.disabled || field.readOnly || field.value.trim()) continue;
        if (field.getAttribute("role") === "combobox") continue;  // dropdowns with search - leave them
        const key = whatIs(field);
        if (!key || !values[key]) continue;
        setValue(field, values[key]);
        filled.push(LABELS[key]);
    }
    return filled;
}
