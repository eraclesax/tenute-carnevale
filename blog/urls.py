from django.urls import path

from . import views

app_name = "blog"

urlpatterns = [
    path("", views.PostList.as_view(), name="list"),
    path("<slug:slug>/", views.PostDetail.as_view(), name="detail"),
    path("<slug:slug>/like/", views.like_post, name="like"),
    path("<slug:slug>/share/", views.share_post, name="share"),
]
