from django.urls import path

from reviews import views

urlpatterns = [
    path("", views.spec_list, name="spec_list"),
]
