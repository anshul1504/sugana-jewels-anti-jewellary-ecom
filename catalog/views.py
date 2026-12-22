from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from content.models import BlogPost, Testimonial

from .models import Category, Collection, Product, Review
from content import pixel
from .search import annotate_rank, search_filter, tokens

SORTS = {
    "newest": ("-created_at", "Newest first"),
    "price_asc": ("price", "Price: Low to High"),
    "price_desc": ("-price", "Price: High to Low"),
    "popular": ("-sold_count", "Popularity"),
}
PER_PAGE_CHOICES = (12, 24, 36)


def _products():
    return Product.objects.filter(is_active=True, category__is_active=True).select_related("category") \
        .prefetch_related("images").annotate(
            avg_rating=Avg("reviews__rating", filter=Q(reviews__is_approved=True)),
            review_count=Count("reviews", filter=Q(reviews__is_approved=True), distinct=True))


def _mixed(queryset, limit):
    """Round-robin across categories so a section never shows only one kind of jewellery."""
    buckets = {}
    for p in queryset:
        buckets.setdefault(p.category_id, []).append(p)
    out = []
    while buckets and len(out) < limit:
        for cid in list(buckets):
            out.append(buckets[cid].pop(0))
            if not buckets[cid]:
                del buckets[cid]
            if len(out) >= limit:
                break
    return out


BUDGETS = [("Under \u20b9499", None, 499), ("\u20b9500 - \u20b9699", 500, 699), ("\u20b9700 - \u20b9999", 700, 999),
           ("\u20b91,000 & above", 1000, None)]
EXPLORE_PAGE = 12


def _explore_qs():
    return _products().order_by("-sold_count", "-is_bestseller", "-id")


def home_more(request):
    """'Load more' on the home page: next page of product cards as HTML."""
    from django.template.loader import render_to_string
    try:
        page_no = max(int(request.GET.get("page", 2)), 1)
    except ValueError:
        page_no = 2
    page = Paginator(_explore_qs(), EXPLORE_PAGE).get_page(page_no)
    html = render_to_string("partials/product_cards.html", {"products": page.object_list}, request=request)
    return JsonResponse({"html": html, "has_more": page.has_next(), "next": page.number + 1})


def home(request):
    base = _products()
    cheapest = base.order_by("price").first()
    hero_product = base.filter(is_featured=True).first() or base.first()
    headlines = {
        "earrings": ("Earrings That Steal The Spotlight", "From delicate everyday drops to statement pieces - Anti-Tarnish &amp; Demi-Fine earrings for every look."),
        "neck-chains": ("Neck Chains For Every Occasion", "Graceful layers and timeless chains that pair beautifully with every outfit."),
        "rings": ("Rings With Beautiful Finishing", "Elegant, easy-to-wear rings designed to keep their shine with proper care."),
        "bracelets": ("Bracelets That Complete Your Look", "Refined Demi-Fine bracelets that add the perfect finishing touch."),
    }
    hero_slides = []
    for cat in Category.objects.filter(is_active=True):
        prod = (base.filter(category=cat, is_featured=True).first() or base.filter(category=cat).first())
        if prod and prod.lifestyle_image:
            title, text = headlines.get(cat.slug, (f"Discover Our {cat.name}", "Elegant Anti-Tarnish &amp; Demi-Fine jewellery."))
            hero_slides.append({"category": cat, "product": prod, "title": title, "text": text})
    from .sales import active_sales

    def tier(lo, hi):
        qs = base
        if lo:
            qs = qs.filter(price__gte=lo)
        if hi:
            qs = qs.filter(price__lte=hi)
        return qs

    budget_tiles = []
    for label, lo, hi in BUDGETS:
        qs = tier(lo, hi)
        n = qs.count()
        if n:
            budget_tiles.append({"label": label, "count": n, "lo": lo, "hi": hi,
                                 "thumbs": [p for p in _mixed(qs.order_by("-id"), 3) if p.main_image]})
    look_products = _mixed(base.filter(images__is_lifestyle=True).distinct().order_by("-id"), 9)
    rv_ids = request.session.get("recently_viewed", [])
    rv_map = {p.pk: p for p in _products().filter(pk__in=rv_ids)}
    explore = Paginator(_explore_qs(), EXPLORE_PAGE).get_page(1)
    return render(request, "home.html", {
        "tab_categories": [{"cat": c, "products": list(base.filter(category=c).order_by("-is_bestseller", "-is_featured", "-id")[:8])}
                           for c in Category.objects.filter(is_active=True, products__is_active=True).distinct()],
        "new_arrivals": _mixed(base.order_by("-id"), 12),
        "budget_tiles": budget_tiles,
        "set_products": list(base.filter(name__icontains=" Set").order_by("-is_featured", "-id")[:5]),
        "look_products": look_products,
        "recently_viewed": [rv_map[i] for i in rv_ids if i in rv_map][:8],
        "explore_products": explore.object_list, "explore_has_more": explore.has_next(),
        "home_sales": [s for s, _ in active_sales() if s.show_on_home][:2],
        "hero_slides": hero_slides,
        "hero_banners": [
            {"desktop": "images/hero/hero-1.jpg", "mobile": "images/hero/hero-1-m.jpg", "url": "/shop/", "label": "Shop all jewellery",
             "eyebrow": "Har Roop Me Khubsoorat", "title": "Elegant Anti-Tarnish & Demi-Fine Jewellery",
             "text": "Trendy, timeless designs for everyday wear, parties and special celebrations.",
             "alt": "Anti-tarnish rings, bracelets and earrings by Sugana Jewels"},
            {"desktop": "images/hero/hero-2.jpg", "mobile": "images/hero/hero-2-m.jpg", "url": "/shop/category/neck-chains/", "label": "Shop neck chains",
             "eyebrow": "Neck Chains", "title": "Chains That Go With Everything",
             "text": "Delicate everyday chains and pendants that dress up any outfit.",
             "alt": "Everyday gold-tone neck chains and earrings"},
            {"desktop": "images/hero/hero-3.jpg", "mobile": "images/hero/hero-3-m.jpg", "url": "/shop/category/earrings/", "label": "Shop earrings",
             "eyebrow": "Earrings", "title": "Earrings For Every Occasion",
             "text": "From dainty studs to statement hoops, find the pair that feels like you.",
             "alt": "Hoop earrings, bracelets and rings for every occasion"},
            {"desktop": "images/hero/hero-4.jpg", "mobile": "images/hero/hero-4-m.jpg", "url": "/shop/?tag=new", "label": "See new arrivals",
             "eyebrow": "New Arrivals", "title": "Fresh Designs, Just Landed",
             "text": "Explore the newest demi-fine pieces added to our collection.",
             "alt": "New arrivals in demi-fine jewellery"},
        ],
        "min_price": cheapest.price if cheapest else None,
        "journal_posts": BlogPost.objects.filter(is_published=True)[:3],
        "total_designs": Product.objects.filter(is_active=True).count(),
        "story_product": base.filter(is_featured=True).exclude(pk=hero_product.pk if hero_product else 0).first(),
        "offer_under": base.filter(price__lte=499).order_by("price").first(),
        "offer_best": base.filter(is_bestseller=True).first(),
        "offer_new": base.filter(is_new=True).exclude(pk=(base.filter(is_bestseller=True).values_list("pk", flat=True).first() or 0)).first(),
        "hero_product": hero_product,
        "categories": Category.objects.filter(is_active=True).annotate(
            n=Count("products", filter=Q(products__is_active=True))).filter(n__gt=0)[:6],
        "featured": _mixed(base.filter(is_featured=True).order_by("id"), 12),
        "bestsellers": _mixed(base.filter(is_bestseller=True).order_by("id"), 8),
        "new_arrivals": base.filter(is_new=True)[:4],
        "collections": Collection.objects.filter(is_active=True)[:2],
        "testimonials": Testimonial.objects.filter(is_active=True)[:6],
    })


def product_list(request, category_slug=None, collection_slug=None, sale_slug=None):
    qs = _products()
    category = collection = sale_obj = None
    if category_slug:
        category = get_object_or_404(Category, slug=category_slug, is_active=True)
        qs = qs.filter(category=category)
    if collection_slug:
        collection = get_object_or_404(Collection, slug=collection_slug, is_active=True)
        qs = qs.filter(collections=collection)

    if sale_slug:
        from .sales import active_sales
        match = next(((s, ids) for s, ids in active_sales() if s.slug == sale_slug), None)
        if not match:
            from django.http import Http404
            raise Http404("This sale is not running right now.")
        sale_obj = match[0]
        qs = qs.filter(pk__in=match[1])
    g = request.GET
    cats = [c for c in g.getlist("category") if c]
    cols = [c for c in g.getlist("collection") if c]
    stones = [s for s in g.getlist("stone") if s]
    mats = [m for m in g.getlist("material") if m]
    if cats:
        qs = qs.filter(category__slug__in=cats)
    if cols:
        qs = qs.filter(collections__slug__in=cols)
    if stones:
        qs = qs.filter(stone_type__in=stones)
    if mats:
        qs = qs.filter(material__in=mats)
    q = g.get("q", "").strip()
    if q:
        qs = qs.filter(search_filter(q))
    for field, lookup in (("min_price", "price__gte"), ("max_price", "price__lte")):
        val = g.get(field, "").strip()
        if val.isdigit():
            qs = qs.filter(**{lookup: val})
    if g.get("in_stock") == "1":
        qs = qs.filter(stock__gt=0)
    if g.get("sale") == "1":
        from .sales import sale_product_ids
        qs = qs.filter(pk__in=sale_product_ids())
    if g.get("tag") == "new":
        qs = qs.filter(is_new=True)
    elif g.get("tag") == "bestseller":
        qs = qs.filter(is_bestseller=True)

    sort = g.get("sort", "relevance" if q else "newest")
    if sort not in SORTS and not (sort == "relevance" and q):
        sort = "relevance" if q else "newest"
    if sort == "relevance":
        qs = annotate_rank(qs, q).distinct().order_by("-search_rank", "-id")
    else:
        qs = qs.distinct().order_by(SORTS[sort][0], "-id")

    try:
        per_page = int(g.get("per_page", PER_PAGE_CHOICES[0]))
    except ValueError:
        per_page = PER_PAGE_CHOICES[0]
    if per_page not in PER_PAGE_CHOICES:
        per_page = PER_PAGE_CHOICES[0]
    page = Paginator(qs, per_page).get_page(g.get("page"))
    if q and page.number == 1:
        pixel.page(request, "Search", search_string=q[:100])

    used = {
        "stone_type": set(Product.objects.filter(is_active=True).values_list("stone_type", flat=True)),
        "material": set(Product.objects.filter(is_active=True).values_list("material", flat=True)),
    }
    selected_cats = set(cats) | ({category.slug} if category else set())
    selected_cols = set(cols) | ({collection.slug} if collection else set())
    title = category.name if category else collection.name if collection else sale_obj.name if sale_obj else \
        ("Sale" if g.get("sale") == "1" else None) or \
        (f'Search: "{q}"' if q else "Our Jewellery")
    return render(request, "catalog/product_list.html", {
        "page": page,
        "title": title,
        "category": category,
        "collection": collection,
        "sale_obj": sale_obj,
        "all_categories": Category.objects.filter(is_active=True),
        "all_collections": Collection.objects.filter(is_active=True),
        "stone_choices": [c for c in Product.STONE_CHOICES if c[0] in used["stone_type"] and c[0] != "none"],
        "material_choices": [c for c in Product.MATERIAL_CHOICES if c[0] in used["material"]],
        "selected_cats": selected_cats,
        "selected_cols": selected_cols,
        "selected_stones": set(stones),
        "selected_mats": set(mats),
        "sorts": ([("relevance", "Best match")] if q else []) + [(k, v[1]) for k, v in SORTS.items()],
        "sort": sort,
        "per_page": per_page,
        "per_page_choices": PER_PAGE_CHOICES,
        "q": q,
        "min_price": g.get("min_price", ""),
        "max_price": g.get("max_price", ""),
        "in_stock": g.get("in_stock") == "1",
        "total": page.paginator.count,
        "has_filters": any([cats, cols, stones, mats, q, g.get("min_price"), g.get("max_price"),
                            g.get("in_stock"), g.get("sale")]),
    })


def product_detail(request, slug):
    product = get_object_or_404(_products(), slug=slug)
    related = _products().filter(category=product.category).exclude(pk=product.pk)[:4]
    in_wishlist = request.user.is_authenticated and request.user.wishlist.filter(product=product).exists()
    viewed = [i for i in request.session.get("recently_viewed", []) if i != product.pk]
    request.session["recently_viewed"] = ([product.pk] + viewed)[:12]
    from .covers import cover_url
    pixel.page(request, "ViewContent", **pixel.product_params(product))
    return render(request, "catalog/product_detail.html", {
        "product": product,
        "product_cover": cover_url(product),
        "images": list(product.images.all()),
        "reviews": product.reviews.filter(is_approved=True),
        "rating": product.rating_summary(),
        "related": related,
        "in_wishlist": in_wishlist,
        "review_state": review_state(request.user, product),
        "max_qty": min(product.stock, 10),
    })


REVIEW_MESSAGES = {
    "anon": "Please log in to write a review.",
    "not_purchased": "Only customers who have received this product can review it.",
    "already": "You have already reviewed this product. Thank you!",
}


def review_state(user, product):
    """'ok' only for a logged-in customer with a delivered order of this product who has not reviewed it yet."""
    from orders.models import OrderItem
    if not user.is_authenticated:
        return "anon"
    if Review.objects.filter(product=product, user=user).exists():
        return "already"
    if not OrderItem.objects.filter(order__user=user, order__status="delivered", product=product).exists():
        return "not_purchased"
    return "ok"


@require_POST
def add_review(request, slug):
    from urllib.parse import quote

    from content.utils import throttled
    product = get_object_or_404(Product, slug=slug, is_active=True)
    back = product.get_absolute_url() + "#reviews"
    state = review_state(request.user, product)
    if state == "anon":
        return redirect(f"/?auth=login&next={quote(back)}&msg=review")
    if state != "ok":
        messages.error(request, REVIEW_MESSAGES[state])
        return redirect(back)
    if throttled(request, "review", 10, 3600):
        messages.error(request, "You are posting too quickly. Please try again later.")
        return redirect(back)
    comment = request.POST.get("comment", "").strip()
    try:
        rating = max(1, min(5, int(request.POST.get("rating", 5))))
    except ValueError:
        rating = 5
    if len(comment) < 5:
        messages.error(request, "Please write a few words about the product.")
        return redirect(back)
    name = request.user.get_full_name() or request.user.email.split("@")[0]
    Review.objects.create(product=product, user=request.user, name=name[:100], email=request.user.email, rating=rating,
                          comment=comment[:2000], verified_purchase=True)
    messages.success(request, "Thank you! Your review has been added.")
    return redirect(back)


def search_suggest(request):
    """Live suggestions for the search popup (JSON): a few products, matching categories and the total number of hits."""
    from content.utils import throttled
    q = request.GET.get("q", "").strip()[:60]
    if len(q) < 2:
        return JsonResponse({"products": [], "categories": [], "total": 0, "q": q})
    if throttled(request, "suggest", 150, 60):
        return JsonResponse({"products": [], "categories": [], "total": 0, "q": q})
    qs = annotate_rank(_products().filter(search_filter(q)), q).distinct().order_by("-search_rank", "-id")
    total = qs.count()
    products = []
    for p in qs[:6]:
        img = p.main_image
        products.append({"name": p.name, "url": p.get_absolute_url(), "category": p.category.name, "price": f"{p.final_price:.0f}",
                         "mrp": f"{p.display_mrp:.0f}" if p.discount_percent else "", "image": img.url if img else "",
                         "sold_out": p.stock <= 0})
    words = set(tokens(q))
    cats = [{"name": c.name, "url": f"/shop/category/{c.slug}/"} for c in Category.objects.filter(is_active=True)
            if any(w[:4] in c.name.lower() for w in words if len(w) >= 3)][:3]
    return JsonResponse({"products": products, "categories": cats, "total": total, "q": q})
