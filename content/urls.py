from django.urls import path

from . import views

app_name = "content"

urlpatterns = [
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("blog/", views.blog, name="blog"),
    path("blog/<slug:slug>/", views.blog_detail, name="blog_detail"),
    path("anti-tarnish-jewellery/", views.info_page("anti-tarnish"), name="anti_tarnish"),
    path("size-guide/", views.info_page("size-guide"), name="size_guide"),
    path("gift-guide/", views.gift_guide, name="gift_guide"),
    path("offers/", views.offers, name="offers"),
    path("testimonials/", views.testimonials, name="testimonials"),
    path("faqs/", views.faqs, name="faqs"),
    path("subscribe/", views.subscribe, name="subscribe"),
    path("jewellery-care/", views.policy_page("care"), name="care"),
    path("how-to-order/", views.policy_page("order"), name="how_to_order"),
    path("shipping-policy/", views.policy_page("delivery"), name="delivery"),
    path("return-and-refund-policy/", views.policy_page("returns"), name="returns"),
    path("privacy-policy/", views.policy_page("privacy"), name="privacy"),
    path("terms-and-conditions/", views.policy_page("terms"), name="terms"),
]
