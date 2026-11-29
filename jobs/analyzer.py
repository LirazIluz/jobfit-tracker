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


def find_skills(text):
    """Return a list of all KNOWN_SKILLS that appear in the text."""
    text_lower = text.lower()
    found = []
    for skill in KNOWN_SKILLS:
        for name in [skill] + SKILL_SYNONYMS.get(skill, []):
            plural = "s?" if len(name) > 2 else ""
            pattern = r"(?<![a-z0-9])" + re.escape(name) + plural + r"(?![a-z0-9+#])"
            if re.search(pattern, text_lower):
                found.append(skill)  # always the main name
                break
    return found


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
