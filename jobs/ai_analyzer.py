import json
import time

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from .analyzer import MY_SKILLS, canonical_skill, has_skill

load_dotenv()

MODEL = "gemini-3.5-flash-lite"
# A different model has its own capacity, so it often works when the main one is busy
FALLBACK_MODEL = "gemini-3.1-flash-lite"
BUSY_CODES = {429, 500, 502, 503, 504}  # rate limit / Google's servers are busy
RETRY_WAITS = [2, 4]  # seconds to wait before the 2nd and 3rd attempt of each model


class AIBusyError(Exception):
    """Gemini is overloaded right now - the user should try again in a minute."""

MY_BACKGROUND = """Coursework: Data Structures, Algorithm Design, Operating Systems and
System Programming, Computer Architecture, Digital Systems, Principles of Programming Languages.
Projects: a Linux shell and ELF tools in C, a multi-threaded STOMP client-server
(Java, C++, Python) over TCP/IP, and a Django REST web app that integrates the Google Gemini LLM API with
prompt engineering, with pytest tests, Docker and CI with GitHub Actions."""

PROMPT = """You are helping a Computer Science student decide whether a job posting fits her.

Her skills: {my_skills}
Her background: {background}

Read the job posting below and return ONLY a JSON object with these keys:
- "location": the city of the job, or "" if not mentioned
- "job_type": one of "STUDENT", "INTERNSHIP", "PART_TIME", "FULL_TIME", or ""
- "required_skills": list of CONCRETE technical skills (short, lowercase),
  for example "python", "rest apis", "llm integration".
  Do NOT include vague words like "coding", "ai" or "technical".
  Do NOT include degrees, years of study, years of experience or availability.
  If the posting has no formal requirements, take the skills from the
  responsibilities ("What you'll do").
  If the posting lists alternatives (for example "Java, C++, or C#"),
  put them together as ONE item: "java / c++ / c#".
  Include required CS fundamentals too (for example "data structures", "algorithms",
  "operating systems").
- "nice_to_have": concrete technical skills marked as an advantage / nice to have
  (same rules as required_skills)
- "skills_missing": items from required_skills that she does NOT have.
  An item with alternatives is missing ONLY if she has NONE of them.
  Example: she has java, so "java / c++ / c#" is NOT missing.
  Treat related skills as the same skill. Examples: git = version control,
  pytest/junit = automated testing, oop = object-oriented programming.
- "nice_missing": items from nice_to_have that she does NOT have (same rules as skills_missing)
- Be STRICT when deciding what she has: a skill counts ONLY if it appears
  in her skills or background. Do not assume skills from related experience
  (for example, using an LLM API does NOT mean she built AI agents).
- "fit_score": a number 0-100, how well she fits the REQUIRED skills
- "summary": 1-2 sentences about the role and the fit. Mention ONLY experience
  that appears in her skills or background. Never invent experience.

Job posting:
{posting}
"""

VAGUE_WORDS = {"ai", "coding", "programming", "technical", "software", "code","professional development", "experience"}


def clean_skills(skills):
    """Remove vague words that are not real technical skills."""
    return [s for s in skills if s.strip().lower() not in VAGUE_WORDS]


def one_per_skill(skills):
    """Keep the first name of each skill: ["version control", "git"] -> ["version control"]."""
    seen, kept = set(), []
    for skill in skills:
        if canonical_skill(skill) not in seen:
            seen.add(canonical_skill(skill))
            kept.append(skill)
    return kept


def remove_skills_she_has(missing, my_skills):
    """The AI sometimes marks an item as missing although she has it, for example
    "git / gitlab" or "version control" when she knows git. The rule is checked again
    in code: an item, one of its alternatives (split by "/"), or another name of it
    (see SKILL_SYNONYMS) that is in her skills is not missing.
    """
    still_missing = []
    for item in missing:
        # the whole item first: "ci/cd" and "tcp/ip" are one skill, not two alternatives
        options = [item] + item.split("/")
        if not any(has_skill(option, my_skills) for option in options if option.strip()):
            still_missing.append(item)
    return still_missing


def percent_have(skills, missing):
    """Return the percent (0-100) of skills that are not in missing."""
    have = len(skills) - len(missing)
    return round(have / len(skills) * 100)


def ask_gemini_json(prompt):
    """Send a prompt to Gemini and return the JSON answer as a Python dict.

    When Google's servers are busy (503 / 429), waits a little longer before each
    new attempt (2s, then 4s - "exponential backoff"), and if the main model is still
    busy, tries a second model. Raises AIBusyError if all of them are busy.
    """
    client = genai.Client(http_options=types.HttpOptions(timeout=30000))
    for model in [MODEL, FALLBACK_MODEL]:
        for attempt in range(len(RETRY_WAITS) + 1):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0,
                    ),
                )
                return json.loads(response.text)
            except errors.APIError as e:
                if e.code not in BUSY_CODES:
                    raise  # a real error (bad key, bad request) - retrying won't help
                if attempt < len(RETRY_WAITS):
                    time.sleep(RETRY_WAITS[attempt])
    raise AIBusyError("Gemini is very busy right now. Try again in a minute.")


def analyze_with_ai(text, my_skills=None, background=None):
    """Analyze a job posting with Gemini.

    my_skills and background come from the user's profile (uploaded CV).
    If they are empty, the defaults written in the code are used.
    """
    my_skills = my_skills or MY_SKILLS
    prompt = PROMPT.format(
        my_skills=", ".join(my_skills),
        background=background or MY_BACKGROUND,
        posting=text,
    )
    result = ask_gemini_json(prompt)

    for key in ["required_skills", "skills_missing", "nice_to_have", "nice_missing"]:
        result[key] = clean_skills(result.get(key, []))
    # One item per skill: "git" and "version control" are the same skill (see SKILL_SYNONYMS),
    # and a skill that is required is not also "nice to have" (the AI sometimes lists it twice)
    for key in ["required_skills", "skills_missing", "nice_to_have", "nice_missing"]:
        result[key] = one_per_skill(result[key])
    required = {canonical_skill(skill) for skill in result["required_skills"]}
    result["nice_to_have"] = [s for s in result["nice_to_have"] if canonical_skill(s) not in required]
    result["nice_missing"] = [s for s in result["nice_missing"] if canonical_skill(s) not in required]
    result["skills_missing"] = remove_skills_she_has(result["skills_missing"], my_skills)
    result["nice_missing"] = remove_skills_she_has(result["nice_missing"], my_skills)

    if result["required_skills"]:
        result["fit_score"] = percent_have(result["required_skills"], result["skills_missing"])
    elif result["nice_to_have"]:
        result["fit_score"] = percent_have(result["nice_to_have"], result["nice_missing"])
    return result
