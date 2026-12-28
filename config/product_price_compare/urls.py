from django.urls import path

from . import views

app_name = 'product_price_compare'

urlpatterns = [
    path('', views.product_list, name='product_list'),
    path('search/', views.product_search_results, name='search'),
    path('products/<int:pk>/', views.product_detail, name='product_detail'),
]
