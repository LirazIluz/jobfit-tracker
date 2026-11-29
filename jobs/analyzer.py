import re

CITIES = [
    "Haifa", "Yokneam", "Tel Aviv", "Beer Sheva", "Jerusalem", "Herzliya",
    "Ramat Gan", "Petah Tikva", "Omer", "Kfar Saba", "Caesarea", "Netanya",
    "Ra'anana", "Rehovot", "Ramat HaSharon",
]

# Order matters: the first type that matches wins
JOB_TYPE_KEYWORDS = {
    "STUDENT": ["student"],
    "INTERNSHIP": ["internship", "intern"],
    "PART_TIME": ["part time", "part-time"],
    "FULL_TIME": ["full time", "full-time"],
}

# Skills we look for in job postings
KNOWN_SKILLS = [
    "python", "c++", "java", "c#", "javascript", "typescript", "sql",
    "linux", "git", "docker", "bash", "networking", "tcp/ip",
    "multithreading", "oop", "rest", "django", "react", "verilog",
    "kubernetes", "aws", "machine learning", "embedded", "jenkins", "cmake", 
    "c", "test automation", "automation", "testing", "debugging",
    "ci/cd", "pytest", "junit", "api", "assembly", "robot framework",
    "llm", "ai agents", "prompt engineering",
]

# Skills I have
MY_SKILLS = [
    "python", "c++", "c", "java", "javascript", "typescript", "sql", "linux", "git", "docker",
    "bash", "networking", "tcp/ip", "multithreading", "oop", "rest", "django",
    "test automation", "automation", "testing", "debugging",
    "ci/cd", "pytest", "junit", "api", "assembly", "llm", "prompt engineering",
]

# Other names for the same skill. The code (not the AI) decides that "k8s" is kubernetes
# and that "version control" is git, so the result is the same every time.
SKILL_SYNONYMS = {
    "git": ["version control", "gitlab", "github", "bitbucket"],
    "kubernetes": ["k8s"],
    "javascript": ["js"],
    "c++": ["cpp"],
    "linux": ["unix"],
    "oop": ["object-oriented", "object oriented"],
    "rest": ["restful", "rest api"],
    "multithreading": ["multi-threading", "concurrency"],
    "networking": ["socket programming", "computer networks"],
    "ci/cd": ["continuous integration", "ci pipelines"],
    "test automation": ["automated testing", "automation testing"],
    "testing": ["unit testing", "unit tests"],
    "bash": ["shell scripting"],
    "machine learning": ["ml"],
    "llm": ["large language model", "llms"],
    "aws": ["amazon web services"],
}
SYNONYM_TO_SKILL = {alias: skill for skill, aliases in SKILL_SYNONYMS.items() for alias in aliases}


def canonical_skill(name):
    """The main name of a skill: "K8s" -> "kubernetes", "Version Control" -> "git"."""
    name = " ".join(name.lower().split())
    return SYNONYM_TO_SKILL.get(name, name)


def has_skill(skill, my_skills):
    """True if the skill (or another name of it) is in my_skills."""
    return canonical_skill(skill) in {canonical_skill(s) for s in my_skills}


# What each kind of job usually asks for. Used to guess a score from the title alone
# when there is no description (jobs from alert emails).
TITLE_AREAS = [
    (r"software|developer|programmer|full[ -]?stack|back[ -]?end|server", ["python", "java", "c++", "sql", "git", "oop"]),
    (r"front[ -]?end|web|ui developer", ["javascript", "typescript", "react", "rest", "git"]),
    (r"devops|cloud|infrastructure|\bsre\b|site reliability|\bit\b|compute|\bhpc\b", ["linux", "bash", "docker", "kubernetes", "ci/cd", "aws"]),
    (r"\bqa\b|quality|automation|\btest|validation|v&v|integration", ["python", "test automation", "testing", "linux", "debugging"]),
    (r"\bdata\b|analyst|analytics|\bbi\b", ["python", "sql", "machine learning"]),
    (r"algorithm|research", ["python", "c++", "machine learning"]),
    (r"machine learning|\bml\b|\bai\b|deep learning|computer vision|\bnlp\b|\bllm", ["python", "machine learning", "llm"]),
    (r"embedded|firmware|\bbsp\b|kernel|driver", ["c", "c++", "linux", "embedded", "debugging"]),
    (r"verification|\bdv\b", ["verilog", "python", "debugging"]),
    (r"hardware|chip|silicon|\bvlsi\b|asic|fpga|\brtl\b|physical design|\bboard|electrical|emulation", ["verilog", "embedded"]),
    (r"network|security|cyber", ["networking", "tcp/ip", "linux", "python"]),
]


def title_estimate(title, my_skills=None):
    """Guess a fit score (0-100) from the job title only, or None if the title says nothing.

    Uses the skills named in the title ("Python Developer Student") together with the
    skills that this kind of job usually asks for (TITLE_AREAS).
    """
    if my_skills is None:
        my_skills = MY_SKILLS
    skills = find_skills(title)
    title_lower = title.lower()
    for pattern, area_skills in TITLE_AREAS:
        if re.search(pattern, title_lower):
            skills += [s for s in area_skills if s not in skills]
    if not skills:
        return None
    return fit_score(skills, my_skills)


# Words that job sites show on a posting that no longer accepts applications
CLOSED_POSTING = re.compile(
    r"(not currently|no longer) accepting applications"
    r"|this (job|position|posting) (is|has been) (closed|filled|expired)"
    r"|(job|position|posting) is no longer available"
    r"|job (posting )?has expired"
    r"|המשרה (כבר )?(אינה|לא) (זמינה|פעילה)",
    re.IGNORECASE,
)


def posting_closed(text):
    """True if the page says that the job doesn't accept applications anymore."""
    return bool(CLOSED_POSTING.search(text))


def find_location(text):
    """Return the first city from CITIES that appears in the text, or ""."""
    text_lower = text.lower()
    for city in CITIES:
        pattern = r"(?<![a-z0-9])" + re.escape(city.lower()) + r"(?![a-z0-9])"
        if re.search(pattern, text_lower):
            return city
    return ""


def find_job_type(text):
    """Return the first job type whose keywords appear in the text, or ""."""
    text_lower = text.lower()
    for key, words in JOB_TYPE_KEYWORDS.items():
        for word in words:
            pattern = r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])"
            if re.search(pattern, text_lower):
                return key
    return ""


def term_in_text(term, text):
    """True if the skill name appears in the text as a whole word ("c" is not in "chip")."""
    plural = "s?" if len(term) > 2 else ""
    pattern = r"(?<![a-z0-9])" + re.escape(term) + plural + r"(?![a-z0-9+#])"
    return re.search(pattern, text.lower()) is not None


def find_skill_terms(text):
    """Like find_skills, but also says which name the text uses for each skill.

    {"git": "version control", "python": "python"} - the name as it is written, in lower case.
    """
    found = {}
    for skill in KNOWN_SKILLS:
        for name in [skill] + SKILL_SYNONYMS.get(skill, []):
            if term_in_text(name, text):
                found[skill] = name
                break
    return found


def find_skills(text):
    """Return a list of all KNOWN_SKILLS that appear in the text (always the main name)."""
    return list(find_skill_terms(text))


def fit_score(skills_found, my_skills=None):
    """Return the percent (0-100) of skills_found that are in my_skills.

    my_skills defaults to MY_SKILLS (the list written in the code).
    """
    if my_skills is None:
        my_skills = MY_SKILLS
    if len(skills_found) == 0:
        return 0
    count = 0
    for skill in skills_found:
        if has_skill(skill, my_skills):
            count += 1
    return round(count / len(skills_found) * 100)
