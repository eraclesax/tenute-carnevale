from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape

from .models import CaratteristicaPost, Commento, Post, ValoreCaratteristicaPost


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

    def test_post_characteristics_and_comment_moderation(self):
        post = Post.objects.get(slug="cantinando-barile")
        trait = CaratteristicaPost.objects.create(nome="Località")
        ValoreCaratteristicaPost.objects.create(post=post, caratteristica=trait, valore="Barile, Basilicata")
        url = post.get_absolute_url()
        self.assertContains(self.client.get(url), "Barile, Basilicata")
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
