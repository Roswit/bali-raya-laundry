
from django.urls import path
from . import views

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('', views.dashboard, name='dashboard'),
    path('pelanggan/', views.pelanggan, name='pelanggan'),
    path('transaksi/', views.transaksi, name='transaksi'),
    path('pembayaran/', views.pembayaran, name='pembayaran'),
    path('pengeluaran/', views.pengeluaran, name='pengeluaran'),
    path('status-cucian/', views.status_cucian, name='status_cucian'),
    path('laporan/', views.laporan, name='laporan'),
    path('notifikasi/', views.notifikasi, name='notifikasi'),
    path('pengaturan/', views.pengaturan, name='pengaturan'),
]
