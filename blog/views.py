from django.utils import timezone
from django.views.generic import DetailView, ListView

from .models import Post


class PublishedPosts:
    def get_queryset(self):
        return Post.objects.filter(published_at__lte=timezone.now()).select_related("author")


class PostList(PublishedPosts, ListView):
    paginate_by = 12


class PostDetail(PublishedPosts, DetailView):
    pass
