from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.utils.translation import override

from PIL import Image

from .models import Commento, Post, Topic


class PublicBlogTests(TestCase):
    fixtures = ("articoli_wordpress",)

    def test_fixture_posts_redirect_from_their_wordpress_urls(self):
        self.assertEqual(Post.objects.count(), 7)
        for post in Post.objects.all():
            with self.subTest(slug=post.slug):
                canonical = post.get_absolute_url()
                self.assertEqual(canonical, f"/blog/{post.slug}/")
                self.assertRedirects(self.client.get(f"/{post.slug}/"), canonical, status_code=301)
                self.assertContains(self.client.get(canonical), escape(post.title))

    @override("it")
    def test_legacy_redirect_preserves_language_query_and_comment_requests(self):
        slug = "cantinando-barile"
        legacy = f"/en/{slug}/?ref=newsletter"
        canonical = f"/en/blog/{slug}/?ref=newsletter"
        self.assertRedirects(self.client.get(legacy), canonical, status_code=301)
        response = self.client.post(legacy, {"descrizione": "Commento"})
        self.assertEqual(response.status_code, 308)
        self.assertEqual(response.url, canonical)

    def test_drafts_are_hidden(self):
        post = Post.objects.create(title="Bozza", slug="bozza", body="Testo")
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse("pages:legacy_post", args=[post.slug])).status_code, 404)

    def test_related_posts_show_only_published_articles_and_exclude_the_current_post(self):
        post = Post.objects.get(slug="cantinando-barile")
        draft = Post.objects.create(title="Correlato in bozza", slug="correlato-in-bozza")
        related = Post.objects.create(title="Correlato pubblico", slug="correlato-pubblico", published_at=timezone.now())
        post.related_posts.add(post, draft)
        self.assertNotContains(self.client.get(post.get_absolute_url()), "Potrebbe anche interessarti")

        post.related_posts.add(related)
        response = self.client.get(post.get_absolute_url())
        self.assertContains(response, "Potrebbe anche interessarti")
        self.assertContains(response, related.get_absolute_url())
        self.assertNotContains(response, draft.title)
        self.assertEqual(list(response.context["related_posts"]), [related])
        self.assertContains(self.client.get(related.get_absolute_url()), post.get_absolute_url())

    def test_blog_list_shows_links_throughout_the_manually_written_excerpt(self):
        post = Post.objects.get(slug="cantinando-barile")
        excerpt = "<p>" + "Introduzione " * 35 + (
            '<a href="/contatti/">Contattaci</a><strong> per informazioni</strong>'
            '<img src="/media/private-preview.png"><script>unsafeExcerpt()</script></p>'
        )
        Post.objects.filter(pk=post.pk).update(excerpt_it=excerpt)
        response = self.client.get(reverse("blog:list"))
        self.assertContains(response, 'href="/contatti/" rel="noopener noreferrer">Contattaci</a>')
        self.assertContains(response, "<strong> per informazioni</strong>")
        self.assertNotContains(response, "private-preview.png")
        self.assertNotContains(response, "unsafeExcerpt")

    def test_article_body_keeps_figures_and_standard_html_but_filters_unsafe_markup(self):
        post = Post.objects.get(slug="cantinando-barile")
        Post.objects.filter(pk=post.pk).update(body_it=(
            '<figure class="image-wrap image-right unknown"><img src="/media/blog/articles/vigna.png" '
            'alt="Vigna" onerror="unsafeEvent()"><figcaption>Filari di Aglianico</figcaption></figure>'
            '<details><summary>Approfondimento</summary><p>Testo</p></details>'
            '<table><tr><td>Barile</td></tr></table>'
            '<img src="javascript:unsafeURL()"><script>unsafeScript()</script>'
        ))
        response = self.client.get(post.get_absolute_url())
        self.assertContains(response, 'class="image-wrap image-right"')
        self.assertContains(response, 'src="/media/blog/articles/vigna.png"')
        self.assertContains(response, '<figcaption>Filari di Aglianico</figcaption>')
        self.assertContains(response, '<summary>Approfondimento</summary>')
        self.assertContains(response, '<td>Barile</td>')
        for unwanted in ("unknown", "unsafeEvent", "unsafeURL", "unsafeScript"):
            self.assertNotContains(response, unwanted)

    def test_editor_can_upload_an_image_and_copy_its_url_from_the_article_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        post = Post.objects.get(slug="cantinando-barile")
        url = reverse("admin:blog_post_change", args=[post.pk])
        png = BytesIO()
        Image.new("RGB", (4, 3)).save(png, format="PNG")
        with TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post(url, {
                "slug": post.slug, "title_it": post.title, "body_it": post.body,
                "body_images-TOTAL_FORMS": 1, "body_images-INITIAL_FORMS": 0,
                "body_images-0-image": SimpleUploadedFile("vigna.png", png.getvalue(), "image/png"),
                "_continue": "1",
            })
            self.assertRedirects(response, url)
            image = post.body_images.get()
            self.assertTrue(image.image.storage.exists(image.image.name))
            page = self.client.get(url)
            self.assertContains(page, image.image.url)
            self.assertContains(page, "image-block image-center")
            self.assertContains(page, "Descrizione pubblica nella lista del blog")

    def test_comment_moderation(self):
        post = Post.objects.get(slug="cantinando-barile")
        url = post.get_absolute_url()
        response = self.client.post(url, {
            "nome_utente": "Maria", "email": "maria@example.com", "descrizione": "Bellissimo evento",
            "approvato": "true",
        })
        self.assertEqual(response.url, f"{url}#commenti")
        comment = Commento.objects.get(post=post)
        self.assertFalse(comment.approvato)
        self.assertNotContains(self.client.get(url), comment.descrizione)
        comment.approvato = True
        comment.save()
        self.assertContains(self.client.get(url), comment.descrizione)
        self.assertNotContains(self.client.get(url), comment.email)

    def test_blog_filters_by_topic_and_date_and_counts_approved_comments(self):
        post = Post.objects.get(slug="cantinando-barile")
        post.topic = Topic.objects.create(name="Eventi", slug="eventi")
        post.save(update_fields=["topic"])
        for approved in (True, False):
            Commento.objects.create(post=post, nome_utente="Maria", email="maria@example.com",
                                    descrizione="Commento", approvato=approved)
        url = reverse("blog:list")
        date = timezone.localtime(post.published_at).date().isoformat()
        response = self.client.get(url, {"topic": "eventi", "date": date})
        self.assertEqual(list(response.context["object_list"]), [post])
        self.assertEqual(response.context["object_list"][0].comment_count, 1)
        response = self.client.get(url, {"topic": "eventi", "date": "2000-01-01"})
        self.assertFalse(response.context["object_list"])

    def test_guest_and_account_can_each_like_once(self):
        post = Post.objects.get(slug="cantinando-barile")
        url = post.get_absolute_url()
        like_url = reverse("blog:like", args=[post.slug])
        self.assertContains(self.client.get(url), "Torna alla lista")
        for _ in range(2):
            self.assertRedirects(self.client.post(like_url), f"{url}#reazioni")
        user = get_user_model().objects.create_user("maria")
        self.client.force_login(user)
        self.client.post(like_url)
        authenticated_client = Client()
        authenticated_client.force_login(user)
        for _ in range(2):
            authenticated_client.post(like_url)
        post.refresh_from_db()
        self.assertEqual(post.likes, 2)

    def test_share_counts_once_per_session(self):
        post = Post.objects.get(slug="cantinando-barile")
        share_url = reverse("blog:share", args=[post.slug])
        self.assertEqual(self.client.get(share_url).status_code, 405)
        for _ in range(3):
            self.assertEqual(self.client.post(share_url).json(), {"shares": 1})
        self.assertEqual(Client().post(share_url).json(), {"shares": 2})
        post.refresh_from_db()
        self.assertEqual(post.shares, 2)
