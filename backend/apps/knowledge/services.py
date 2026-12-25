import re
from functools import reduce
from operator import or_

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector

from .models import Article


def search(queryset, text):
    """Articles matching any meaningful word of the text, best first."""
    words = list(dict.fromkeys(re.findall(r"\w+", text.lower())))[:30]
    if not words:
        return queryset.none()
    query = reduce(or_, (SearchQuery(word, config="english") for word in words))
    vector = SearchVector("title", weight="A", config="english") + SearchVector(
        "body", weight="B", config="english"
    )
    return (
        queryset.annotate(document=vector, rank=SearchRank(vector, query))
        .filter(document=query)
        .order_by("-rank", "title")
    )


def approved_matches(text, limit=4):
    return list(search(Article.objects.filter(status=Article.Status.APPROVED), text)[:limit])
