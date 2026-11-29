import datetime

from django.db import models
from .analyzer import find_location, find_job_type, find_skills, fit_score, MY_SKILLS


class Profile(models.Model):
    """The user's skills and background, extracted from an uploaded CV.

    For now the app has one user, so there is one profile (pk=1).
    The CV file itself is NOT stored - only the skills and a short summary.
    """
    skills = models.JSONField(default=list, blank=True)
    background = models.TextField(blank=True)
    # My CV as a Word file, used as the template for tailored CVs (stays on this computer)
    cv_template = models.BinaryField(null=True, blank=True)
    cv_template_name = models.CharField(max_length=200, blank=True)
    # Details for filling application forms (name, email, phone, LinkedIn...).
    # Stored only in the local database, never in the code or on GitHub.
    application_info = models.JSONField(default=dict, blank=True)
    # Answers to questions that repeat in forms: [{"question": "family member", "answer": "No"}]
    saved_answers = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get_current(cls):
        profile, _ = cls.objects.get_or_create(pk=1)
        return profile


def get_my_skills():
    """Skills from the uploaded CV, or the default MY_SKILLS if there is no CV yet."""
    profile = Profile.objects.filter(pk=1).first()
    if profile and profile.skills:
        return profile.skills
    return MY_SKILLS


def get_my_background():
    """Background from the uploaded CV, or "" if there is no CV yet."""
    profile = Profile.objects.filter(pk=1).first()
    return profile.background if profile else ""

class JobApplication(models.Model):
 
    class Status(models.TextChoices):
        SAVED = "SAVED", "Saved"
        APPLIED = "APPLIED", "Applied"
        INTERVIEW = "INTERVIEW", "Interview"
        REJECTED = "REJECTED", "Rejected"
        OFFER = "OFFER", "Offer"

    class JobType(models.TextChoices):
        STUDENT = "STUDENT", "Student"
        PART_TIME = "PART_TIME", "Part-time"
        FULL_TIME = "FULL_TIME", "Full-time"
        INTERNSHIP = "INTERNSHIP", "Internship"

    company = models.CharField(max_length=200)
    title = models.CharField(max_length=200)
    location = models.CharField(max_length=100, blank=True)
    job_type = models.CharField(max_length=20, choices=JobType.choices, blank=True)
    url = models.URLField(blank=True)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SAVED)
    cv_version = models.CharField(max_length=100, blank=True)
    applied_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    # The date of the next step: an interview, a home assignment, a follow-up call...
    next_step_date = models.DateField(null=True, blank=True)
    fit_score = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.company} - {self.title}"

    def save(self, *args, **kwargs):
        # When a job becomes "Applied", remember the date (used for follow-up reminders)
        if self.status == self.Status.APPLIED and not self.applied_date:
            self.applied_date = datetime.date.today()
        if self.description:
            if not self.location:
                self.location = find_location(self.description)
            if not self.job_type:
                self.job_type = find_job_type(self.description)   
            # Keep the score that was sent (from the analysis the user saw).
            # Only if there is none, calculate it with the regex analysis.
            if self.fit_score is None:
                skills = find_skills(self.description)
                self.fit_score = fit_score(skills, get_my_skills())        
        super().save(*args, **kwargs)


class WatchedCompany(models.Model):
    """A company whose open positions are fetched automatically from its job board."""

    class Source(models.TextChoices):
        GREENHOUSE = "GREENHOUSE", "Greenhouse"
        GREENHOUSE_EU = "GREENHOUSE_EU", "Greenhouse (EU)"
        LEVER = "LEVER", "Lever"
        LEVER_EU = "LEVER_EU", "Lever (EU)"
        SMARTRECRUITERS = "SMARTRECRUITERS", "SmartRecruiters"
        COMEET = "COMEET", "Comeet"

    name = models.CharField(max_length=200)
    source = models.CharField(max_length=20, choices=Source.choices)
    slug = models.CharField(max_length=100)  # the company's name in the job board URL
    last_checked = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        unique_together = ("source", "slug")

    def __str__(self):
        return self.name


class FoundJob(models.Model):
    """A student position that the automatic feed found (not saved yet)."""
    company = models.CharField(max_length=200)
    title = models.CharField(max_length=300)
    url = models.URLField(max_length=500, unique=True)
    location = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    job_type = models.CharField(max_length=20, blank=True)
    skills_found = models.JSONField(default=list, blank=True)
    skills_missing = models.JSONField(default=list, blank=True)
    fit_score = models.IntegerField(null=True, blank=True)
    hidden = models.BooleanField(default=False)  # the user saved or hid it
    seen = models.BooleanField(default=False)    # shown as "NEW" until the user saw it
    closed = models.BooleanField(default=False)  # the company doesn't publish it anymore
    # Where it came from when not from a followed company, e.g. "LinkedIn email"
    origin = models.CharField(max_length=50, blank=True)
    found_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fit_score", "-found_at"]

    def __str__(self):
        return f"{self.company} - {self.title}"
