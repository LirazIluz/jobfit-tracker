// Fills an application form with the details from "My profile" in JobFit,
// and answers questions that the user saved an answer for ("Saved answers").
// This function runs INSIDE the job site's page (chrome.scripting.executeScript),
// so it must not use anything from outside it.
// It only fills EMPTY fields it recognizes and never clicks "Submit" -
// the user checks the form, uploads the CV and submits it herself.
function jobfitFillForm(info, savedAnswers) {
    savedAnswers = savedAnswers || [];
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
    // withQuestion: also the whole question text (only for saved answers - for the fixed
    // rules it is too broad: "Phone (we may also email you)" must stay a phone field)
    function describe(field, withQuestion) {
        // The field's own name comes first: it is the strongest hint (name="phone" is a phone field
        // even when its label says "Phone (we may also email you)")
        const parts = [field.name, field.id, field.getAttribute("autocomplete"),
                       field.getAttribute("aria-label"), field.placeholder];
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
            if (withQuestion) parts.push(question.textContent.slice(0, 400));
        }
        return parts.filter(Boolean).map(p => p.toLowerCase().replace(/[*:]/g, "").trim());
    }

    function whatIs(field) {
        // Check the hints from the strongest one; in each, the first rule that matches wins
        for (const part of describe(field)) {
            for (const [key, pattern] of RULES) {
                if (pattern.test(part)) return key;
            }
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

    // ---------- saved answers ----------
    // A question matches a saved answer when its text contains the saved words,
    // e.g. "family member" matches "Do you have a family member working at Mobileye?"
    // The text of the question around a field: go up from the field while the
    // container still holds only this one visible field (hidden inputs don't count)
    function questionText(field) {
        let text = "";
        let node = field.parentElement;
        for (let level = 0; node && level < 6; level++, node = node.parentElement) {
            const fields = [...node.querySelectorAll("input, textarea, select")]
                .filter(f => f.type !== "hidden" && f.getClientRects().length);
            if (fields.length > 1 && !(field.type === "radio" && fields.every(f => f.name === field.name))) break;
            text = node.textContent;
        }
        return text.slice(0, 600).toLowerCase();
    }

    function savedAnswerFor(field) {
        const text = (describe(field, true).join(" ") + " " + questionText(field)).replace(/\s+/g, " ");
        for (const item of savedAnswers) {
            if (text.includes(item.question.toLowerCase())) return item;
        }
        return null;
    }

    // The option whose text is the answer ("No" chooses "No", not "Not sure")
    function bestOption(options, answer) {
        const want = answer.trim().toLowerCase();
        const texts = options.map(o => o.text.trim().toLowerCase());
        let index = texts.indexOf(want);
        if (index < 0) index = texts.findIndex(t => t.startsWith(want + " ") || t.startsWith(want + ","));
        if (index < 0 && (want === "yes" || want === "no")) index = yesNoOption(texts, want === "no");
        return index;
    }

    // Options written as sentences: "I don't have any family member working here" is the "No".
    // Chosen only when exactly one real option says no and exactly one says yes.
    const NEGATIVE = /(^|\s)(no|not|none|never|don't|dont|do not|doesn't|does not|haven't|have not|isn't|is not|am not|לא|אין)(\s|[,.]|$)|n't(\s|$)/;
    function yesNoOption(texts, wantNo) {
        const real = texts.map((t, i) => [t, i]).filter(([t]) => t && !/^(select|choose|please select|--)/.test(t));
        if (real.length !== 2) return -1;
        const negatives = real.filter(([t]) => NEGATIVE.test(t));
        if (negatives.length !== 1) return -1;
        const positive = real.find(([t]) => !NEGATIVE.test(t));
        return wantNo ? negatives[0][1] : positive[1];
    }

    function shortQuestion(item) {
        return `"${item.question}" → ${item.answer}`;
    }

    // Dropdowns
    for (const select of document.querySelectorAll("select")) {
        if (select.disabled || !select.getClientRects().length) continue;
        if (select.selectedIndex > 0 && select.value) continue;  // already answered
        const item = savedAnswerFor(select);
        if (!item) continue;
        const options = Array.from(select.options);
        const index = bestOption(options.map(o => ({ text: o.textContent })), item.answer);
        if (index < 0) continue;
        select.value = options[index].value;
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
        filled.push(shortQuestion(item));
    }

    // Yes/No radio buttons - the question is shared by the whole group
    const groups = {};
    for (const radio of document.querySelectorAll('input[type="radio"]')) {
        if (radio.name) (groups[radio.name] = groups[radio.name] || []).push(radio);
    }
    for (const radios of Object.values(groups)) {
        if (radios.some(r => r.checked) || !radios[0].getClientRects().length) continue;
        const text = questionText(radios[0]).replace(/\s+/g, " ");
        const item = savedAnswers.find(a => text.includes(a.question.toLowerCase()));
        if (!item) continue;
        const labels = radios.map(r => ({ text: (r.labels && r.labels[0] ? r.labels[0].textContent : r.value) || "" }));
        const index = bestOption(labels, item.answer);
        if (index < 0) continue;
        radios[index].click();
        filled.push(shortQuestion(item));
    }

    // Text questions without a fixed rule (e.g. "How did you hear about us?")
    for (const field of document.querySelectorAll("input, textarea")) {
        const isText = field instanceof HTMLTextAreaElement || TEXT_TYPES.includes(field.type);
        if (!isText || !field.getClientRects().length || field.disabled || field.readOnly || field.value.trim()) continue;
        if (field.getAttribute("role") === "combobox" || whatIs(field)) continue;
        const item = savedAnswerFor(field);
        if (!item) continue;
        setValue(field, item.answer);
        filled.push(shortQuestion(item));
    }
    return filled;
}
