from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("cart/", views.cart_detail, name="cart"),
    path("cart/add/<int:product_id>/", views.cart_add, name="add"),
    path("cart/update/", views.cart_update, name="update"),
    path("cart/remove/", views.cart_remove, name="remove"),
    path("cart/clear/", views.cart_clear, name="clear"),
    path("cart/coupon/", views.apply_coupon, name="coupon"),
    path("checkout/", views.checkout, name="checkout"),
    path("order/<str:number>/thank-you/", views.order_success, name="success"),
    path("track-order/", views.track_order, name="track"),
    path("order/<str:number>/invoice/", views.invoice, name="invoice"),
    path("pay/verify/", views.pay_verify, name="pay_verify"),
    path("pay/<str:number>/", views.pay, name="pay"),
    path("razorpay/webhook/", views.razorpay_webhook, name="razorpay_webhook"),
]
