from django.contrib import messages
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import DetailView, ListView
from django.utils.translation import gettext as _

from .forms import CommentoForm
from .models import Post


class PublishedPosts:
    def get_queryset(self):
        return Post.objects.filter(published_at__lte=timezone.now()).select_related("author")


class PostList(PublishedPosts, ListView):
    paginate_by = 12


class PostDetail(PublishedPosts, DetailView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if "comment_form" not in context:
            context["comment_form"] = CommentoForm()
        context["comments"] = self.object.commenti.filter(approvato=True)
        context["specs"] = self.object.caratteristiche.select_related("caratteristica")
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = CommentoForm(request.POST, request.FILES)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.post = self.object
            comment.save()
            messages.success(request, _("Commento ricevuto e in attesa di moderazione."))
            return redirect(f"{self.object.get_absolute_url()}#commenti")
        return self.render_to_response(self.get_context_data(comment_form=form))
