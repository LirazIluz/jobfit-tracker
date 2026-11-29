import re

from rest_framework import serializers
from .models import JobApplication, Profile, WatchedCompany, FoundJob, get_my_skills
from .analyzer import title_estimate
from .cv_parser import normalize_skills
from .eligibility import check_eligibility


class JobApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobApplication
        fields = "__all__"

    def validate(self, data):
        company = data.get("company", self.instance.company if self.instance else "")
        title = data.get("title", self.instance.title if self.instance else "")

        duplicates = JobApplication.objects.filter(
            company__iexact=company,      
            title__iexact=title,          
        )

        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)  

        if duplicates.exists():     
            raise serializers.ValidationError("You already saved this job!")

        return data

class AnalyzeSerializer(serializers.Serializer):
    text = serializers.CharField(style={"base_template": "textarea.html"})


# The details the browser extension can fill in application forms
APPLICATION_FIELDS = [
    "first_name", "last_name", "email", "phone", "city", "linkedin", "github", "portfolio",
    "university", "degree", "graduation", "gpa", "availability", "year_of_study",
]


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ["skills", "background", "cv_template_name", "application_info", "saved_answers", "updated_at"]
        read_only_fields = ["cv_template_name", "updated_at"]

    def validate_application_info(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("application_info must be an object.")
        unknown = set(value) - set(APPLICATION_FIELDS)
        if unknown:
            raise serializers.ValidationError(f"Unknown fields: {', '.join(sorted(unknown))}")
        cleaned = {}
        for key, text in value.items():
            if not isinstance(text, str) or len(text) > 300:
                raise serializers.ValidationError(f"{key} must be text (up to 300 characters).")
            if text.strip():
                cleaned[key] = text.strip()
        return cleaned

    def validate_saved_answers(self, value):
        """A list of {"question": words from the question, "answer": the answer to choose}."""
        if not isinstance(value, list) or len(value) > 50:
            raise serializers.ValidationError("saved_answers must be a list (up to 50 answers).")
        cleaned = []
        for item in value:
            if not isinstance(item, dict) or set(item) != {"question", "answer"}:
                raise serializers.ValidationError('Each answer needs exactly "question" and "answer".')
            question, answer = item["question"], item["answer"]
            if not isinstance(question, str) or not isinstance(answer, str):
                raise serializers.ValidationError("Questions and answers must be text.")
            question, answer = question.strip(), answer.strip()
            if not question and not answer:
                continue  # an empty row in the form
            if len(question) < 3 or len(question) > 100 or not answer or len(answer) > 300:
                raise serializers.ValidationError(
                    f'"{question[:40]}": the question needs 3-100 characters and an answer (up to 300).')
            cleaned.append({"question": question, "answer": answer})
        return cleaned

    def validate_skills(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("skills must be a list of strings.")
        return normalize_skills(value)


class UploadCVSerializer(serializers.Serializer):
    cv = serializers.FileField()


# comeet.com/jobs/<company-name>/<company UID like 98.008>, also on comeet.co
COMEET_LINK = re.compile(r"comeet\.com?/jobs/([a-z0-9-]+)/([0-9a-f]{2}\.[0-9a-f]{3})", re.IGNORECASE)


class WatchedCompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = WatchedCompany
        fields = ["id", "name", "source", "slug", "last_checked", "last_error"]
        read_only_fields = ["last_checked", "last_error"]
        # A pasted link is longer than the saved slug (max 100), it is shortened in validate()
        extra_kwargs = {"slug": {"max_length": 1000}}

    def validate(self, data):
        """Accept a full job board link too, e.g. jobs.eu.lever.co/mobileye."""
        raw = data.get("slug", "").strip()

        if "myworkdayjobs.com" in raw.lower():
            # Workday blocks automatic requests (see README), so explain instead of failing later
            raise serializers.ValidationError(
                {"slug": "Workday sites (NVIDIA, Intel...) block automatic reading. "
                         "Use the browser extension on their job pages instead."}
            )

        comeet = COMEET_LINK.search(raw)
        if comeet:
            data["source"] = "COMEET"
            data["slug"] = f"{comeet.group(1).lower()}/{comeet.group(2).upper()}"
            return data
        if data.get("source") == "COMEET":
            raise serializers.ValidationError(
                {"slug": "For Comeet paste a link to the careers page, e.g. comeet.com/jobs/acme/A1.00B"})

        slug = raw
        for domain, source in [("jobs.eu.lever.co/", "LEVER_EU"),
                               ("jobs.lever.co/", "LEVER"),
                               (".eu.greenhouse.io/", "GREENHOUSE_EU"),
                               ("greenhouse.io/", "GREENHOUSE"),
                               ("smartrecruiters.com/", "SMARTRECRUITERS")]:
            position = raw.lower().find(domain)
            if position != -1:
                slug = raw[position + len(domain):]  # keep the case, e.g. "Zadara"
                data["source"] = source
                break
        slug = slug.split("/")[0].split("?")[0]
        if not slug or len(slug) > 100 or not slug.replace("-", "").replace("_", "").isalnum():
            raise serializers.ValidationError(
                {"slug": "Enter the job board link (e.g. jobs.eu.lever.co/mobileye) or just the name (mobileye)."}
            )
        data["slug"] = slug
        return data


class FoundJobSerializer(serializers.ModelSerializer):
    # Entry requirements (graduation year, GPA...) compared with the profile - see eligibility.py
    eligibility = serializers.SerializerMethodField()
    # A guess from the title for jobs without a description (no fit score yet)
    title_estimate = serializers.SerializerMethodField()

    class Meta:
        model = FoundJob
        fields = "__all__"
        read_only_fields = [f.name for f in FoundJob._meta.fields if f.name != "hidden"]

    def get_eligibility(self, job):
        if "profile_info" not in self.context:  # read the profile once for the whole list
            self.context["profile_info"] = Profile.get_current().application_info
        return check_eligibility(job.description, self.context["profile_info"])

    def get_title_estimate(self, job):
        if job.fit_score is not None:
            return None
        if "my_skills" not in self.context:
            self.context["my_skills"] = get_my_skills()
        return title_estimate(job.title, self.context["my_skills"])


class TailorCVSerializer(serializers.Serializer):
    text = serializers.CharField(style={"base_template": "textarea.html"})


class FetchJobSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=2000)
