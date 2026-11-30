from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape

from .models import Post


class PublicBlogTests(TestCase):
    fixtures = ("articoli_wordpress",)

    def test_fixture_posts_are_visible_at_their_wordpress_urls(self):
        self.assertEqual(Post.objects.count(), 7)
        for post in Post.objects.all():
            with self.subTest(slug=post.slug):
                self.assertContains(self.client.get(post.get_absolute_url()), escape(post.title))

    def test_drafts_are_hidden(self):
        post = Post.objects.create(title="Bozza", slug="bozza", body="Testo")
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse("blog:detail", args=[post.slug])).status_code, 404)
