from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    JobApplicationViewSet, WatchedCompanyViewSet, FoundJobViewSet, AnalyzeView, AnalyzeAIView,
    SmartAnalyzeView, ProfileView, UploadCVView, UploadTemplateView, TailorCVView,
    DownloadTailoredCVView, FetchJobView,
)

router = DefaultRouter()
router.register(r"jobs", JobApplicationViewSet)
router.register(r"companies", WatchedCompanyViewSet)
router.register(r"found-jobs", FoundJobViewSet)

urlpatterns = [
    path("analyze/", AnalyzeView.as_view()),
    path("", include(router.urls)),
    path("analyze-ai/", AnalyzeAIView.as_view()),
    path("analyze-smart/", SmartAnalyzeView.as_view()),
    path("profile/", ProfileView.as_view()),
    path("profile/upload-cv/", UploadCVView.as_view()),
    path("profile/upload-template/", UploadTemplateView.as_view()),
    path("tailor-cv/", TailorCVView.as_view()),
    path("tailor-cv/download/", DownloadTailoredCVView.as_view()),
    path("fetch-job/", FetchJobView.as_view()),
]