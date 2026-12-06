from django.urls import path

from reviews import views

urlpatterns = [
    path("", views.spec_list, name="spec_list"),
    path("upload/", views.upload, name="upload"),
    path("specs/<int:pk>/", views.spec_detail, name="spec_detail"),
]
