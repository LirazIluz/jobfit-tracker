from rest_framework import viewsets, mixins
from .models import JobApplication, Profile, WatchedCompany, FoundJob, get_my_skills, get_my_background
from rest_framework.response import Response
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from .analyzer import find_location, find_job_type, find_skills, fit_score, has_skill, posting_closed
from rest_framework import generics
from .serializers import (
    JobApplicationSerializer, AnalyzeSerializer, ProfileSerializer, UploadCVSerializer,
    WatchedCompanySerializer, FoundJobSerializer, TailorCVSerializer, FetchJobSerializer,
)
from rest_framework.decorators import action
from .feed import refresh_feed
from .cv_tailor import read_template, tailor_cv, build_cv, docx_to_pdf
from django.http import HttpResponse
from django.shortcuts import render
from .ai_analyzer import analyze_with_ai
from .cv_parser import extract_text_from_pdf, extract_profile_with_ai
from .eligibility import check_eligibility
from .email_alerts import import_email_alerts
from .job_link import JobLinkError, fetch_job_from_link

MAX_CV_SIZE = 5 * 1024 * 1024  # 5 MB


def ai_error_text(error):
    """A short message for the user - Gemini's raw errors are long JSON texts."""
    return str(error)[:200]


class JobApplicationViewSet(viewsets.ModelViewSet):
    queryset = JobApplication.objects.all()
    serializer_class = JobApplicationSerializer

    def perform_create(self, serializer):
        job = serializer.save()
        # Saved from the extension or a link: the same job in "New jobs" is done
        if job.url:
            FoundJob.objects.filter(url=job.url).update(hidden=True)

def basic_analysis(text, my_skills):
    """Analyze a posting with keyword matching (regex). Fast, free and always works."""
    skills = find_skills(text)
    missing = []
    for skill in skills:
        if not has_skill(skill, my_skills):
            missing.append(skill)

    return {
        "location": find_location(text),
        "job_type": find_job_type(text),
        "skills_found": skills,
        "skills_missing": missing,
        "fit_score": fit_score(skills, my_skills),
    }


class AnalyzeView(generics.GenericAPIView):
    serializer_class = AnalyzeSerializer
    def post(self, request):
        text = request.data.get("text", "")
        if not text:
            return Response(
                {"error": "text is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(basic_analysis(text, get_my_skills()))


def home(request):
    return render(request, "jobs/index.html")


class AnalyzeAIView(generics.GenericAPIView):
    serializer_class = AnalyzeSerializer

    def post(self, request):
        text = request.data.get("text", "")
        if not text:
            return Response(
                {"error": "text is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = analyze_with_ai(text, get_my_skills(), get_my_background())
        except Exception as e:
            return Response(
                {"error": f"AI analysis failed: {ai_error_text(e)}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(result)


class ProfileView(generics.RetrieveUpdateAPIView):
    """GET: see my skills. PUT/PATCH: fix the skills by hand."""
    serializer_class = ProfileSerializer

    def get_object(self):
        return Profile.get_current()


class UploadCVView(generics.GenericAPIView):
    """POST a PDF CV -> the AI extracts the skills and saves them in the profile."""
    serializer_class = UploadCVSerializer
    parser_classes = [MultiPartParser]

    def post(self, request):
        cv = request.FILES.get("cv")
        if not cv:
            return Response({"error": "cv file is required"},
                            status=status.HTTP_400_BAD_REQUEST)
        if not cv.name.lower().endswith(".pdf"):
            return Response({"error": "Only PDF files are supported"},
                            status=status.HTTP_400_BAD_REQUEST)
        if cv.size > MAX_CV_SIZE:
            return Response({"error": "The file is too large (max 5 MB)"},
                            status=status.HTTP_400_BAD_REQUEST)

        try:
            text = extract_text_from_pdf(cv)
        except Exception:
            return Response({"error": "Could not read this PDF"},
                            status=status.HTTP_400_BAD_REQUEST)
        if not text:
            return Response({"error": "No text found in the PDF (is it a scanned image?)"},
                            status=status.HTTP_400_BAD_REQUEST)

        try:
            extracted = extract_profile_with_ai(text)
        except Exception as e:
            return Response({"error": f"AI extraction failed: {ai_error_text(e)}"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        profile = Profile.get_current()
        profile.skills = extracted["skills"]
        profile.background = extracted["background"]
        profile.save()
        return Response(ProfileSerializer(profile).data)


class SmartAnalyzeView(generics.GenericAPIView):
    """One analysis for the "Analyze" button.

    Tries the AI analysis first (it understands context). If the AI is not
    available (no API key, Google is busy, timeout...), it falls back to the
    regex analysis, so the user always gets an answer. "source" tells which one was used.
    """
    serializer_class = AnalyzeSerializer

    def post(self, request):
        text = request.data.get("text", "")
        if not text:
            return Response(
                {"error": "text is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        my_skills = get_my_skills()
        eligibility = check_eligibility(text, Profile.get_current().application_info)

        # "No longer accepting applications": warn, and take the job off the New jobs list
        closed = posting_closed(text)
        url = str(request.data.get("url", ""))
        if closed and url:
            FoundJob.objects.filter(url=url).update(closed=True)

        try:
            result = analyze_with_ai(text, my_skills, get_my_background())
            result["source"] = "ai"
            result["eligibility"] = eligibility
            result["closed"] = closed
            return Response(result)
        except Exception:
            basic = basic_analysis(text, my_skills)
            return Response({
                "closed": closed,
                "eligibility": eligibility,
                "source": "basic",
                "location": basic["location"],
                "job_type": basic["job_type"],
                "required_skills": basic["skills_found"],
                "skills_missing": basic["skills_missing"],
                "nice_to_have": [],
                "nice_missing": [],
                "fit_score": basic["fit_score"],
                "summary": "",
            })


class WatchedCompanyViewSet(viewsets.ModelViewSet):
    """The companies whose job boards are checked automatically."""
    queryset = WatchedCompany.objects.all()
    serializer_class = WatchedCompanySerializer


class FoundJobViewSet(mixins.ListModelMixin,
                      mixins.UpdateModelMixin,
                      viewsets.GenericViewSet):
    """Student positions found by the automatic feed.

    GET  /api/found-jobs/            list (hidden and closed jobs are not shown)
    POST /api/found-jobs/refresh/    check all watched companies for new positions
    POST /api/found-jobs/<id>/save/  move a found job to "My applications"
                                     (optional: {"status": "APPLIED", "fit_score": 80})
    POST /api/found-jobs/mark-seen/  the user saw the list - remove the "NEW" marks
    PATCH /api/found-jobs/<id>/      {"hidden": true} to hide a job
    """
    queryset = FoundJob.objects.filter(hidden=False, closed=False)
    serializer_class = FoundJobSerializer

    @action(detail=False, methods=["post"])
    def refresh(self, request):
        result = refresh_feed(get_my_skills())
        emails = import_email_alerts()
        result["new_jobs"] += emails["new_jobs"]
        result["email_jobs"] = emails["new_jobs"]
        result["email_configured"] = emails["configured"]
        result["errors"] += emails["errors"]
        return Response(result)

    @action(detail=False, methods=["post"], url_path="mark-seen")
    def mark_seen(self, request):
        updated = FoundJob.objects.filter(seen=False).update(seen=True)
        return Response({"marked": updated})

    @action(detail=True, methods=["post"], url_path="save")
    def save_job(self, request, pk=None):
        found = self.get_object()
        serializer = JobApplicationSerializer(data={
            "company": found.company,
            "title": found.title[:200],
            "url": found.url,
            "location": found.location,
            "description": found.description,
            # The score the user saw (e.g. from the AI analysis), or the feed's score
            "fit_score": request.data.get("fit_score", found.fit_score),
            "status": request.data.get("status", JobApplication.Status.SAVED),
            "cv_version": str(request.data.get("cv_version", ""))[:100],
        })
        serializer.is_valid(raise_exception=True)  # also rejects duplicates
        serializer.save()
        found.hidden = True
        found.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


MAX_TEMPLATE_SIZE = 2 * 1024 * 1024  # 2 MB
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class UploadTemplateView(generics.GenericAPIView):
    """POST my CV as a Word file (.docx). It is the template for tailored CVs."""
    serializer_class = UploadCVSerializer
    parser_classes = [MultiPartParser]

    def post(self, request):
        cv = request.FILES.get("cv")
        if not cv or not cv.name.lower().endswith(".docx"):
            return Response({"error": "Please upload your CV as a Word file (.docx)"},
                            status=status.HTTP_400_BAD_REQUEST)
        if cv.size > MAX_TEMPLATE_SIZE:
            return Response({"error": "The file is too large (max 2 MB)"},
                            status=status.HTTP_400_BAD_REQUEST)
        data = cv.read()
        try:
            template = read_template(data)
        except Exception as e:
            return Response({"error": f"Can't use this file as a template: {e}"},
                            status=status.HTTP_400_BAD_REQUEST)

        profile = Profile.get_current()
        profile.cv_template = data
        profile.cv_template_name = cv.name[:200]
        profile.save()
        return Response({"cv_template_name": profile.cv_template_name, "title": template["title"]})


class TailorCVView(generics.GenericAPIView):
    """POST {"text": job posting} -> a proposal: new title, profile and skills order."""
    serializer_class = TailorCVSerializer

    def post(self, request):
        text = request.data.get("text", "")
        profile = Profile.get_current()
        if not text:
            return Response({"error": "text is required"}, status=status.HTTP_400_BAD_REQUEST)
        if not profile.cv_template:
            return Response({"error": "Upload your CV as a Word file first (My profile)"},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            proposal = tailor_cv(bytes(profile.cv_template), text)
        except Exception as e:
            return Response({"error": f"Tailoring failed: {ai_error_text(e)}"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(proposal)


class DownloadTailoredCVView(generics.GenericAPIView):
    """POST the approved title, profile and skills -> the tailored Word file."""

    def post(self, request):
        profile = Profile.get_current()
        if not profile.cv_template:
            return Response({"error": "Upload your CV as a Word file first (My profile)"},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            docx = build_cv(
                bytes(profile.cv_template),
                str(request.data.get("title", "")),
                str(request.data.get("profile", "")),
                request.data.get("skills", []),
            )
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        if request.data.get("format") == "pdf":
            pdf = docx_to_pdf(docx)
            if pdf is None:
                return Response(
                    {"error": "PDF needs Microsoft Word (or LibreOffice) on this computer"},
                    status=status.HTTP_501_NOT_IMPLEMENTED,
                )
            response = HttpResponse(pdf, content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="Liraz_Iluz_CV.pdf"'
            return response

        response = HttpResponse(docx, content_type=DOCX_TYPE)
        response["Content-Disposition"] = 'attachment; filename="Liraz_Iluz_CV.docx"'
        return response


class FetchJobView(generics.GenericAPIView):
    """POST {"url": job link} -> the job's title, company, location and description."""
    serializer_class = FetchJobSerializer

    def post(self, request):
        url = request.data.get("url", "").strip()
        if not url:
            return Response({"error": "url is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(fetch_job_from_link(url))
        except JobLinkError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
