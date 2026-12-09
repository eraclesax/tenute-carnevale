from django.contrib import messages
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.generic import DetailView, ListView
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from config.reactions import reaction_visitor
from mail.notifications import notify_feedback

from .forms import CommentoForm, PostFilterForm
from .models import Post, PostLike, PostShare


def redirect_legacy_post(request, slug):
    """Reindirizza un vecchio URL pubblico al blog, preservando la query e gli invii dei form."""
    post = get_object_or_404(Post, slug=slug, published_at__lte=timezone.now())
    destination = post.get_absolute_url()
    if query := request.META.get("QUERY_STRING"):
        destination += f"?{query}"
    return redirect(destination, permanent=True, preserve_request=request.method not in {"GET", "HEAD"})


class PublishedPosts:
    def get_queryset(self):
        return Post.objects.filter(published_at__lte=timezone.now()).select_related("author", "topic")


class PostList(PublishedPosts, ListView):
    paginate_by = 12

    def get_queryset(self):
        self.filters = PostFilterForm(self.request.GET)
        posts = super().get_queryset().annotate(
            comment_count=Count("commenti", filter=Q(commenti__approvato=True)),
        )
        self.filters.is_valid()
        if topic := self.filters.cleaned_data.get("topic"):
            posts = posts.filter(topic=topic)
        if date := self.filters.cleaned_data.get("date"):
            posts = posts.filter(published_at__date=date)
        return posts

    def get_context_data(self, **kwargs):
        return super().get_context_data(filters=self.filters, **kwargs)


class PostDetail(PublishedPosts, DetailView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if "comment_form" not in context:
            context["comment_form"] = CommentoForm()
        context["related_posts"] = self.object.related_posts.filter(
            published_at__lte=timezone.now(),
        ).exclude(pk=self.object.pk)
        context["comments"] = self.object.commenti.filter(approvato=True)
        context["liked"] = has_liked(self.request, self.object, reaction_visitor(self.request))
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = CommentoForm(request.POST, request.FILES)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.post = self.object
            with transaction.atomic():
                comment.save()
                notify_feedback(
                    "email_on_comment", "Nuovo commento · Tenute Carnevale",
                    f"Hai ricevuto un commento all’articolo «{self.object.title}».",
                )
            messages.success(request, _("Commento ricevuto e in attesa di moderazione."))
            return redirect(f"{self.object.get_absolute_url()}#commenti")
        return self.render_to_response(self.get_context_data(comment_form=form))

def has_liked(request, post, visitor):
    """Indica se l’account o il visitatore hanno già apprezzato l’articolo."""
    identity = Q(visitor=visitor)
    if request.user.is_authenticated:
        identity |= Q(user=request.user)
    return PostLike.objects.filter(identity, post=post).exists()


@require_POST
@transaction.atomic
def like_post(request, slug):
    """Registra un Mi piace per articolo e account o sessione ospite, poi torna alla scheda."""
    post = get_object_or_404(Post, slug=slug, published_at__lte=timezone.now())
    visitor = reaction_visitor(request)
    if not has_liked(request, post, visitor):
        identity = {"user": request.user} if request.user.is_authenticated else {"visitor": visitor}
        _, created = PostLike.objects.get_or_create(post=post, **identity)
        if created:
            Post.objects.filter(pk=post.pk).update(likes=F("likes") + 1)
    if request.headers.get("Accept") == "application/json":
        post.refresh_from_db(fields=["likes"])
        return JsonResponse({"likes": post.likes})
    return redirect(f"{post.get_absolute_url()}#reazioni")


@require_POST
@transaction.atomic
def share_post(request, slug):
    """Conta una condivisione per sessione e articolo pubblicato e restituisce il totale in JSON."""
    post = get_object_or_404(Post, slug=slug, published_at__lte=timezone.now())
    _, created = PostShare.objects.get_or_create(post=post, visitor=reaction_visitor(request))
    if created:
        Post.objects.filter(pk=post.pk).update(shares=F("shares") + 1)
        post.refresh_from_db(fields=["shares"])
    return JsonResponse({"shares": post.shares})
