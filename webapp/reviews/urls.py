from django.urls import path

from reviews import views

urlpatterns = [
    path("", views.home, name="home"),
    path("specifications/", views.spec_list, name="spec_list"),
    path("data-packages/", views.tdp_list, name="tdp_list"),
    path("definitions/", views.definitions, name="definitions"),
    path("profiles/", views.profile_list, name="profile_list"),
    path("profiles/new/", views.profile_new, name="profile_new"),
    path("profiles/<slug:name>/edit/", views.profile_edit, name="profile_edit"),
    path("profiles/<slug:name>/save-as/", views.profile_save_as, name="profile_save_as"),
    path("profiles/<slug:name>/", views.profile_detail, name="profile_detail"),
    path("profiles/<slug:name>/rev/<str:rev>/", views.profile_revision, name="profile_revision"),
    path("profiles/<slug:name>/rev/<str:rev>/export.yaml", views.profile_export, name="profile_export"),
    path("upload/", views.upload, name="upload"),
    path("specs/<int:pk>/", views.spec_detail, name="spec_detail"),
    path("specs/<int:pk>/notes/", views.spec_notes, name="spec_notes"),
    path("specs/<int:pk>/retranslate/", views.retranslate_view, name="retranslate"),
    path("specs/<int:pk>/approve-informational/", views.approve_informational_view, name="approve_informational"),
    path("specs/<int:pk>/unassigned/", views.unassigned, name="unassigned"),
    path("specs/<int:pk>/review.csv", views.export_review, name="export_review"),
    path("specs/<int:pk>/tests.csv", views.export_tests, name="export_tests"),
    path("specs/<int:pk>/original/", views.original_file, name="original_file"),
    path("specs/<int:pk>/source.csv", views.source_csv, name="source_csv"),
    path("specs/<int:pk>/req/<path:req_id>/code/", views.requirement_code, name="requirement_code"),
    path("specs/<int:pk>/req/<path:req_id>/not-applicable/", views.requirement_not_applicable, name="requirement_not_applicable"),
    path("specs/<int:pk>/req/<path:req_id>/signoff/", views.requirement_signoff, name="requirement_signoff"),
    path("specs/<int:pk>/req/<path:req_id>/tests/run/", views.test_run, name="test_run"),
    path("specs/<int:pk>/req/<path:req_id>/tests/<int:test_id>/rerun/", views.test_rerun, name="test_rerun"),
    path("specs/<int:pk>/req/<path:req_id>/tests/<int:test_id>/delete/", views.test_delete, name="test_delete"),
    path("specs/<int:pk>/req/<path:req_id>/", views.requirement, name="requirement"),
]
