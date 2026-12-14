from django.urls import path

from . import views

app_name = "converter"

urlpatterns = [
    path("", views.index, name="index"),
    path("api/jobs/", views.create_job, name="create_job"),
    path("api/jobs/<uuid:job_id>/", views.job_status, name="job_status"),
    path("download/<uuid:job_id>/", views.download, name="download"),
    path("health/", views.health, name="health"),
]
