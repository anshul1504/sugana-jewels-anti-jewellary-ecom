from django.shortcuts import redirect
from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("", views.dashboard, name="dashboard"),
    path("orders/", views.orders_list, name="orders"),
    path("orders/<str:number>/", views.order_detail, name="order_detail"),
    path("orders/<str:number>/cancel/", views.cancel_order, name="cancel_order"),
    path("orders/<str:number>/reorder/", views.reorder, name="reorder"),
    path("orders/<str:number>/report-damage/", views.claim_new, name="claim_new"),
    path("claims/", views.claims, name="claims"),
    path("claims/<int:pk>/", views.claim_detail, name="claim_detail"),
    path("addresses/", views.addresses, name="addresses"),
    path("addresses/new/", views.address_edit, name="address_new"),
    path("addresses/<int:pk>/edit/", views.address_edit, name="address_edit"),
    path("addresses/<int:pk>/delete/", views.address_delete, name="address_delete"),
    path("details/", views.account_details, name="details"),
    path("wishlist/", views.wishlist, name="wishlist"),
    path("wishlist/toggle/<int:product_id>/", views.wishlist_toggle, name="wishlist_toggle"),
    # password reset lives in the login popup; old page links simply open the popup
    path("password-forgot/", views.password_forgot, name="password_forgot"),
    path("password-reset-apply/", views.password_reset_apply, name="password_reset_apply"),
    path("password-reset/", RedirectView.as_view(url="/?auth=forgot", query_string=False), name="password_reset"),
    path("password-reset/<uidb64>/<token>/", lambda request, uidb64, token: redirect(f"/?auth=reset&uid={uidb64}&token={token}"),
         name="password_reset_confirm"),
]
