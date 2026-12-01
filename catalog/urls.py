from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("shop/", views.product_list, name="list"),
    path("search/suggest/", views.search_suggest, name="search_suggest"),
    path("home/more/", views.home_more, name="home_more"),
    path("shop/category/<slug:category_slug>/", views.product_list, name="category"),
    path("shop/collection/<slug:collection_slug>/", views.product_list, name="collection"),
    path("sale/<slug:sale_slug>/", views.product_list, name="sale"),
    path("product/<slug:slug>/", views.product_detail, name="detail"),
    path("product/<slug:slug>/review/", views.add_review, name="review"),
]
