from uuid import uuid4


def reaction_visitor(request):
    """Restituisce l’identificativo del visitatore conservato nella sessione Django."""
    visitor = request.session.get("blog_visitor")
    if visitor is None:
        visitor = str(uuid4())
        request.session["blog_visitor"] = visitor
    return visitor

