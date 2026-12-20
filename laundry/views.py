from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.dateparse import parse_date
from django.core.exceptions import ValidationError
from django.db import transaction as db_transaction
from datetime import date
from decimal import Decimal, InvalidOperation
from django.db.models import Sum, Q
from .models import Pelanggan, Transaksi, Pembayaran, Pengeluaran, RiwayatStatusCucian, Notifikasi, PengaturanLaundry, TransaksiGateway
import json
from calendar import monthrange
import calendar
from django.utils import timezone
import midtransclient
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.http import Http404
from django.http import HttpResponse
from urllib.request import urlopen
from urllib.parse import urlparse

# ==========================================
# LOGIN
# ==========================================

def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            login(request, user)
            return redirect('dashboard')

        return render(request, 'laundry/login.html', {
            'error': 'Username atau password salah!'
        })

    return render(request, 'laundry/login.html')


# ==========================================
# LOGOUT
# ==========================================

def logout_view(request):
    logout(request)
    return redirect('login')

# ==========================================
# DATA PELANGGAN
# TAMBAH, EDIT, HAPUS, DAN TAMPILKAN
# ==========================================

@login_required(login_url='login')
def pelanggan(request):

    # PROSES TAMBAH, EDIT, DAN HAPUS
    if request.method == 'POST':

        aksi = request.POST.get('aksi')

        # ----------------------------------
        # TAMBAH PELANGGAN
        # ----------------------------------

        if aksi == 'tambah':

            nama = request.POST.get('nama_pelanggan', '').strip()
            telepon = request.POST.get('no_telepon', '').strip()
            alamat = request.POST.get('alamat', '').strip()
            jenis = request.POST.get('jenis_pelanggan')
            tanggal = parse_date(
                request.POST.get('tanggal_terdaftar', '')
            )

            if not all([nama, telepon, alamat, jenis, tanggal]):
                messages.error(
                    request,
                    'Semua data pelanggan wajib diisi dengan benar.'
                )
                return redirect('pelanggan')

            Pelanggan.objects.create(
                nama_pelanggan=nama,
                no_telepon=telepon,
                alamat=alamat,
                jenis_pelanggan=jenis,
                tanggal_terdaftar=tanggal
            )

            messages.success(
                request,
                'Pelanggan berhasil ditambahkan.'
            )

            return redirect('pelanggan')

        # ----------------------------------
        # EDIT PELANGGAN
        # ----------------------------------

        elif aksi == 'edit':

            id_pelanggan = request.POST.get('id_pelanggan')

            data_pelanggan = get_object_or_404(
                Pelanggan,
                id_pelanggan=id_pelanggan
            )

            nama = request.POST.get('nama_pelanggan', '').strip()
            telepon = request.POST.get('no_telepon', '').strip()
            alamat = request.POST.get('alamat', '').strip()
            jenis = request.POST.get('jenis_pelanggan')
            tanggal = parse_date(
                request.POST.get('tanggal_terdaftar', '')
            )

            if not all([nama, telepon, alamat, jenis, tanggal]):
                messages.error(
                    request,
                    'Perubahan gagal. Periksa kembali semua data pelanggan.'
                )
                return redirect('pelanggan')

            data_pelanggan.nama_pelanggan = nama
            data_pelanggan.no_telepon = telepon
            data_pelanggan.alamat = alamat
            data_pelanggan.jenis_pelanggan = jenis
            data_pelanggan.tanggal_terdaftar = tanggal

            data_pelanggan.save()

            messages.success(
                request,
                'Data pelanggan berhasil diperbarui.'
            )

            return redirect('pelanggan')

        # ----------------------------------
        # HAPUS PELANGGAN
        # ----------------------------------

        elif aksi == 'hapus':

            id_pelanggan = request.POST.get('id_pelanggan')

            data_pelanggan = get_object_or_404(
                Pelanggan,
                id_pelanggan=id_pelanggan
            )

            try:
                data_pelanggan.delete()

                messages.success(
                    request,
                    'Data pelanggan berhasil dihapus.'
                )

            except Exception:
                messages.error(
                    request,
                    'Data pelanggan tidak dapat dihapus karena masih digunakan oleh transaksi.'
                )

            return redirect('pelanggan')

        else:

            messages.error(
                request,
                'Aksi tidak dikenali.'
            )

            return redirect('pelanggan')

    # ----------------------------------
    # MENAMPILKAN DATA PELANGGAN
    # ----------------------------------

    daftar_pelanggan = Pelanggan.objects.all().order_by(
        '-tanggal_terdaftar'
    )

    context = {
        'daftar_pelanggan': daftar_pelanggan,

        'total_pelanggan': Pelanggan.objects.count(),

        'total_jemput': Pelanggan.objects.filter(
            jenis_pelanggan='Antar-Jemput'
        ).count(),

        'total_langsung': Pelanggan.objects.filter(
            jenis_pelanggan='Datang Langsung'
        ).count(),
    }

    return render(
        request,
        'laundry/pelanggan.html',
        context
    )


# ==========================================
# TRANSAKSI LAUNDRY
# TAMBAH DAN TAMPILKAN TRANSAKSI
# ==========================================

@login_required(login_url='login')
def transaksi(request):

    # ----------------------------------
    # MENYIMPAN TRANSAKSI BARU
    # ----------------------------------

    if request.method == 'POST':

        try:
            # MENGAMBIL ID PELANGGAN
            pelanggan_id = request.POST.get('pelanggan')

            if not pelanggan_id:
                raise ValueError('Silakan pilih pelanggan terlebih dahulu.')

            pelanggan = Pelanggan.objects.get(
                pk=pelanggan_id
            )

            # MENGAMBIL TANGGAL
            tanggal_masuk = parse_date(
                request.POST.get('tanggal_masuk', '')
            )

            tanggal_estimasi = parse_date(
                request.POST.get('tanggal_estimasi', '')
            )

            if not tanggal_masuk or not tanggal_estimasi:
                raise ValueError('Tanggal masuk dan tanggal estimasi wajib diisi.')

            if tanggal_estimasi < tanggal_masuk:
                raise ValueError('Tanggal estimasi tidak boleh sebelum tanggal masuk.')

            # MENGAMBIL DETAIL LAYANAN
            jenis_layanan = request.POST.get('jenis_layanan')
            keterangan = request.POST.get('keterangan')
            satuan = request.POST.get('satuan')

            if jenis_layanan not in dict(Transaksi.PILIHAN_LAYANAN):
               raise ValueError('Jenis layanan tidak valid.')

            if keterangan not in dict(Transaksi.PILIHAN_KETERANGAN):
               raise ValueError('Keterangan transaksi tidak valid.')

            if satuan not in dict(Transaksi.PILIHAN_SATUAN):
               raise ValueError('Satuan transaksi tidak valid.')

            # MENGAMBIL NILAI ANGKA
            berat = Decimal(request.POST.get('berat') or '0')
            harga = Decimal(request.POST.get('harga_per_kg') or '0')
            dp = Decimal(request.POST.get('dp') or '0')
            if not berat.is_finite() or not harga.is_finite() or not dp.is_finite():
               raise ValueError('Nominal transaksi harus berupa angka valid.')

            if berat <= 0:
                raise ValueError('Berat atau jumlah cucian harus lebih dari nol.')

            if harga <=0:
                raise ValueError('Harga harus lebih dari nol.')

            if dp < 0:
                raise ValueError('DP tidak boleh negatif.')

            total_biaya = berat * harga

            if dp > total_biaya:
                raise ValueError('DP tidak boleh melebihi total biaya.')

            # MENYIMPAN TRANSAKSI KE DATABASE
            data_transaksi = Transaksi.objects.create(
                pelanggan=pelanggan,
                tanggal_masuk=tanggal_masuk,
                tanggal_estimasi=tanggal_estimasi,
                jenis_layanan=jenis_layanan,
                keterangan=keterangan,
                satuan=satuan,
                berat=berat,
                harga_per_kg=harga,
                dp=dp,
                status_cucian='Diterima'
            )


            # ==========================================
            # MEMBUAT NOTIFIKASI STATUS AWAL DITERIMA
            # ==========================================

            pengaturan = PengaturanLaundry.objects.filter(pk=1).first()

            if pengaturan and pengaturan.notif_status:
                buat_notifikasi(
                    jenis='Status Cucian',
                    informasi=(
                        f'Transaksi ID {data_transaksi.pk} telah diterima '
                        f'dan sedang menunggu proses laundry.'
                   ),
                   transaksi=data_transaksi,
                   kode_event=f'Status Cucian-Diterima-{data_transaksi.pk}'
            )

            # ==========================================
            # MEMBUAT NOTIFIKASI DP
            # ==========================================

            if dp > 0 and pengaturan and pengaturan.notif_dp:
               buat_notifikasi(
                   jenis='Pembayaran',
                   informasi=(
                        f'DP sebesar Rp {dp:,.0f} telah dicatat untuk '
                        f'transaksi ID {data_transaksi.pk}.'
                   ),
                   transaksi=data_transaksi,
                   kode_event=f'Pembayaran-DP-{data_transaksi.pk}'
               )


            # ==========================================
            # PESAN BERHASIL
            # ==========================================

            messages.success(
                request,
                'Transaksi laundry berhasil ditambahkan.'
            )

        except Pelanggan.DoesNotExist:
            messages.error(
                request,
                'Pelanggan tidak ditemukan. Silakan pilih pelanggan yang tersedia.'
            )

        except (ValueError, InvalidOperation) as e:
            messages.error(
                request,
                f'Gagal menyimpan transaksi: {str(e)}'
            )

        except (ValidationError, TypeError) as e:
            messages.error(
                request,
                f'Data transaksi tidak valid: {str(e)}'
            )

        except Exception as e:
            print('ERROR TRANSAKSI:', repr(e))

            messages.error(
                request,
                f'Terjadi kesalahan saat menyimpan transaksi: {str(e)}'
            )

        return redirect('transaksi')

    # ----------------------------------
    # MENAMPILKAN DATA TRANSAKSI
    # ----------------------------------

    daftar_transaksi = Transaksi.objects.select_related(
        'pelanggan'
    ).all()

    daftar_pelanggan = Pelanggan.objects.all()

    context = {
        'daftar_transaksi': daftar_transaksi,
        'daftar_pelanggan': daftar_pelanggan,
        'pilihan_layanan': Transaksi.PILIHAN_LAYANAN,
        'pilihan_keterangan': Transaksi.PILIHAN_KETERANGAN,
        'pilihan_satuan': Transaksi.PILIHAN_SATUAN,
        'pilihan_status': Transaksi.PILIHAN_STATUS,
    }

    return render(
        request,
        'laundry/transaksi.html',
        context
    )

# ==========================================
# PEMBAYARAN
# TAMBAH, TAMPILKAN, DAN HITUNG PEMBAYARAN
# ==========================================

@login_required(login_url='login')
def pembayaran(request):

    # ==========================================
    # MENYIMPAN PEMBAYARAN BARU
    # ==========================================

    if request.method == 'POST':

        try:
            transaksi_id = request.POST.get('transaksi_id')

            if not transaksi_id:
                raise ValueError(
                    'Silakan pilih transaksi terlebih dahulu.'
                )

            tanggal = parse_date(
                request.POST.get('tanggal_pembayaran', '')
            )

            if not tanggal:
                raise ValueError(
                    'Tanggal pembayaran wajib diisi.'
                )

            tunai = Decimal(
                request.POST.get('jumlah_tunai') or '0'
            )

            qris = Decimal(
                request.POST.get('jumlah_qris') or '0'
            )

            # ==================================
            # VALIDASI NOMINAL PEMBAYARAN
            # ==================================

            if not tunai.is_finite() or not qris.is_finite():
                raise ValueError(
                    'Nominal pembayaran harus berupa angka valid.'
                )

            if tunai < 0 or qris < 0:
                raise ValueError(
                    'Nominal pembayaran tidak boleh negatif.'
                )

            total_bayar = tunai + qris

            if total_bayar <= 0:
                raise ValueError(
                    'Masukkan nominal pembayaran tunai atau QRIS.'
                )

            # ==================================
            # VALIDASI DAN SIMPAN KE DATABASE
            # ==================================

            with db_transaction.atomic():

                try:
                    data_transaksi = (
                        Transaksi.objects
                        .select_for_update()
                        .get(pk=transaksi_id)
                    )

                except Transaksi.DoesNotExist:
                    raise ValueError(
                        'Transaksi tidak ditemukan.'
                    )

                # Hitung sisa tagihan terbaru
                sisa_tagihan = data_transaksi.sisa_pembayaran

                if sisa_tagihan <= 0:
                    raise ValueError(
                        'Transaksi ini sudah lunas.'
                    )

                if total_bayar > sisa_tagihan:
                    raise ValueError(
                        'Pembayaran melebihi sisa tagihan. '
                        f'Sisa tagihan saat ini Rp {sisa_tagihan:,.0f}.'
                    )

                # ==================================
                # MENENTUKAN METODE PEMBAYARAN
                # ==================================

                if tunai > 0 and qris > 0:
                    metode = 'Tunai + QRIS'

                elif tunai > 0:
                    metode = 'Tunai'

                else:
                    metode = 'QRIS'

                # ==================================
                # MEMBUAT DATA PEMBAYARAN
                # ==================================

                pembayaran_baru = Pembayaran(
                    transaksi=data_transaksi,
                    tanggal_pembayaran=tanggal,
                    jumlah_tunai=tunai,
                    jumlah_qris=qris,
                    jumlah_pembayaran=total_bayar,
                    metode_pembayaran=metode
                )
                # Validasi model dan simpan
                pembayaran_baru.full_clean()
                pembayaran_baru.save()

                # ==================================
                # NOTIFIKASI PEMBAYARAN
                # ==================================

                buat_notifikasi(
                    jenis='Pembayaran',
                    informasi=(
                        f'Pembayaran sebesar Rp {total_bayar:,.0f} '
                        f'melalui {metode} telah diterima untuk '
                        f'transaksi ID {data_transaksi.pk}. '
                        f'Sisa tagihan Rp {data_transaksi.sisa_pembayaran:,.0f}.'
                    ),
                    transaksi=data_transaksi,
                    kode_event=f'Pembayaran-{pembayaran_baru.pk}'
                )

                # ==================================
                # CEK APAKAH TRANSAKSI SUDAH LUNAS
                # ==================================

                if data_transaksi.sisa_pembayaran <= 0:

                    pengaturan = PengaturanLaundry.objects.filter(
                        pk=1
                    ).first()

                    if pengaturan and pengaturan.notif_lunas:
                        buat_notifikasi(
                            jenis='Pembayaran',
                            informasi=(
                                f'Transaksi ID {data_transaksi.pk} '
                                f'telah lunas.'
                            ),
                            transaksi=data_transaksi,
                            kode_event=f'Pembayaran-Lunas-{data_transaksi.pk}'
                        )

            messages.success(
                request,
                'Pembayaran berhasil disimpan.'
            )

        # ======================================
        # MENANGANI KESALAHAN VALIDASI
        # ======================================

        except (
            ValueError,
            InvalidOperation,
            ValidationError
        ) as e:

            if isinstance(e, ValidationError):
                pesan = '; '.join(e.messages)
            else:
                pesan = str(e)

            messages.error(
                request,
                f'Gagal menyimpan pembayaran: {pesan}'
            )

        except Exception as e:

            print(
                'ERROR PEMBAYARAN:',
                repr(e)
            )

            messages.error(
                request,
                f'Terjadi kesalahan saat menyimpan pembayaran: {str(e)}'
            )

        return redirect('pembayaran')

    # ==========================================
    # MENGAMBIL SELURUH DATA TRANSAKSI
    # ==========================================

    semua_transaksi = (
        Transaksi.objects
        .select_related('pelanggan')
        .prefetch_related('pembayaran')
        .all()
    )

    # ==========================================
    # TRANSAKSI YANG BELUM LUNAS
    # ==========================================

    transaksi_belum_lunas = [
        item
        for item in semua_transaksi
        if item.sisa_pembayaran > 0
    ]

    # ==========================================
    # RIWAYAT PEMBAYARAN
    # ==========================================

    riwayat_pembayaran = (
        Pembayaran.objects
        .select_related(
            'transaksi',
            'transaksi__pelanggan'
        )
        .order_by(
            '-tanggal_pembayaran',
            '-pk'
        )
    )

    # ==========================================
    # TOTAL PEMBAYARAN MASUK
    # TERMASUK DP DAN PEMBAYARAN BERIKUTNYA
    # ==========================================

    total_pembayaran_masuk = sum(
        (
            item.total_sudah_dibayar
            for item in semua_transaksi
        ),
        Decimal('0')
    )

    # ==========================================
    # TOTAL SISA PEMBAYARAN
    # ==========================================

    total_sisa_pembayaran = sum(
        (
            item.sisa_pembayaran
            for item in semua_transaksi
        ),
        Decimal('0')
    )

    # ==========================================
    # JUMLAH TRANSAKSI BELUM LUNAS
    # ==========================================

    jumlah_belum_lunas = len(
        transaksi_belum_lunas
    )

    # ==========================================
    # DATA UNTUK HTML
    # ==========================================

    context = {
        'total_pembayaran_masuk': total_pembayaran_masuk,
        'total_sisa_pembayaran': total_sisa_pembayaran,
        'jumlah_belum_lunas': jumlah_belum_lunas,
        'transaksi_belum_lunas': transaksi_belum_lunas,
        'riwayat_pembayaran': riwayat_pembayaran,
    }

    return render(
        request,
        'laundry/pembayaran.html',
        context
    )


# ==========================================
# KONFIGURASI MIDTRANS
# ==========================================

def midtrans_api():
    return midtransclient.CoreApi(
        is_production=settings.MIDTRANS_IS_PRODUCTION,
        server_key=settings.MIDTRANS_SERVER_KEY,
        client_key=settings.MIDTRANS_CLIENT_KEY
    )


# ==========================================
# MEMBUAT QRIS DINAMIS MIDTRANS
# ==========================================

@login_required(login_url='login')
def buat_qris(request, transaksi_id):

    try:
        data_transaksi = get_object_or_404(
            Transaksi.objects.select_related('pelanggan'),
            pk=transaksi_id
        )

        sisa = data_transaksi.sisa_pembayaran

        if sisa <= 0:
            messages.error(request, 'Transaksi ini sudah lunas.')
            return redirect('pembayaran')

        # QRIS Midtrans menggunakan nominal Rupiah bulat.
        if sisa != sisa.to_integral_value():
            messages.error(
                request,
                'Sisa tagihan harus berupa Rupiah bulat untuk pembayaran QRIS.'
            )
            return redirect('pembayaran')

        # Gunakan QRIS pending yang masih tersimpan jika ada.
        gateway_lama = TransaksiGateway.objects.filter(
            transaksi=data_transaksi,
            status='pending'
        ).exclude(
            qr_code_url=''
        ).first()

        if gateway_lama:
            return render(
                request,
                'laundry/qris.html',
                {
                    'gateway': gateway_lama,
                    'data_transaksi': data_transaksi,
                }
            )

        order_id = (
            f'BRL-{data_transaksi.pk}-'
            f'{timezone.now().strftime("%Y%m%d%H%M%S%f")}'
        )

        api = midtrans_api()

        hasil = api.charge({
            'payment_type': 'qris',
            'transaction_details': {
                'order_id': order_id,
                'gross_amount': int(sisa),
            },
        })

        # Ambil URL gambar QRIS dari respons Midtrans.
        qr_action = next(
            (
                item for item in hasil.get('actions', [])
                if item.get('name') == 'generate-qr-code'
            ),
            None
        )

        if not qr_action or not qr_action.get('url'):
            raise ValueError(
                'Midtrans tidak mengembalikan URL QR Code.'
            )

        gateway = TransaksiGateway.objects.create(
            transaksi=data_transaksi,
            order_id=order_id,
            transaction_id=hasil.get('transaction_id', ''),
            jumlah=sisa,
            status=hasil.get('transaction_status', 'pending'),
            qr_code_url=qr_action['url'],
        )

        return render(
            request,
            'laundry/qris.html',
            {
                'gateway': gateway,
                'data_transaksi': data_transaksi,
            }
        )

    except Exception as e:
        print('ERROR MEMBUAT QRIS:', repr(e))
        messages.error(
            request,
            f'Gagal membuat QRIS: {str(e)}'
        )
        return redirect('pembayaran')

# ==========================================
# NOTIFIKASI PEMBAYARAN DARI MIDTRANS
# ==========================================

@csrf_exempt
@require_POST
def midtrans_notifikasi(request):

    try:
        payload = json.loads(request.body.decode('utf-8'))

        order_id = payload.get('order_id')

        if not order_id:
            return JsonResponse(
                {'status': 'order_id tidak ditemukan'},
                status=400
            )

        gateway = TransaksiGateway.objects.filter(
            order_id=order_id
        ).first()

        if not gateway:
            return JsonResponse(
                {'status': 'Transaksi gateway tidak ditemukan'},
                status=404
            )

        # Periksa status langsung ke Midtrans.
        api = midtrans_api()
        hasil = api.transactions.notification(payload)

        status = hasil.get('transaction_status', '')
        fraud_status = hasil.get('fraud_status')
        gross_amount = Decimal(
            str(hasil.get('gross_amount', '0'))
        )

        # Pastikan data pembayaran sesuai.
        if (
            hasil.get('order_id') != gateway.order_id
            or gross_amount != gateway.jumlah
        ):
            return JsonResponse(
                {'status': 'Data transaksi tidak cocok'},
                status=400
            )

        with db_transaction.atomic():

            gateway = (
                TransaksiGateway.objects
                .select_for_update()
                .get(pk=gateway.pk)
            )

            # Cegah pembayaran tercatat dua kali.
            if gateway.status == 'settlement':
                return JsonResponse(
                    {'status': 'sudah diproses'}
                )

            gateway.transaction_id = hasil.get(
                'transaction_id',
                gateway.transaction_id
            )

            gateway.status = status
            gateway.save()

            # QRIS dianggap berhasil setelah dikonfirmasi Midtrans.
            berhasil = (
                status == 'settlement'
                and hasil.get('status_code') == '200'
                and fraud_status in (None, 'accept')
            )

            if berhasil:

                data_transaksi = (
                    Transaksi.objects
                    .select_for_update()
                    .get(pk=gateway.transaksi_id)
                )

                # Pastikan pembayaran tidak melebihi sisa tagihan.
                if gateway.jumlah > data_transaksi.sisa_pembayaran:
                    print(
                        'PERHATIAN: Pembayaran Midtrans berhasil, '
                        'tetapi nominal melebihi sisa tagihan.'
                    )

                    return JsonResponse(
                        {'status': 'perlu pemeriksaan manual'},
                        status=200
                    )

                # Catat pembayaran QRIS yang telah dikonfirmasi.
                pembayaran_baru = Pembayaran(
                    transaksi=data_transaksi,
                    tanggal_pembayaran=timezone.localdate(),
                    jumlah_tunai=Decimal('0'),
                    jumlah_qris=gateway.jumlah,
                    jumlah_pembayaran=gateway.jumlah,
                    metode_pembayaran='QRIS',
                )

                pembayaran_baru.full_clean()
                pembayaran_baru.save()

                # Buat notifikasi pembayaran berhasil.
                buat_notifikasi(
                    jenis='Pembayaran',
                    informasi=(
                        f'Pembayaran QRIS sebesar Rp '
                        f'{gateway.jumlah:,.0f} berhasil diterima '
                        f'untuk transaksi ID {data_transaksi.pk}.'
                    ),
                    transaksi=data_transaksi,
                    kode_event=(
                        f'Pembayaran-Midtrans-{gateway.order_id}'
                    )
                )

                # Periksa apakah transaksi sudah lunas.
                if data_transaksi.sisa_pembayaran <= 0:

                    pengaturan = PengaturanLaundry.objects.filter(
                        pk=1
                    ).first()

                    if pengaturan and pengaturan.notif_lunas:
                        buat_notifikasi(
                            jenis='Pembayaran',
                            informasi=(
                                f'Transaksi ID {data_transaksi.pk} '
                                f'telah lunas.'
                            ),
                            transaksi=data_transaksi,
                            kode_event=(
                                f'Pembayaran-Lunas-{data_transaksi.pk}'
                            )
                        )

        return JsonResponse({'status': 'OK'})

    except Exception as e:
        print('ERROR NOTIFIKASI MIDTRANS:', repr(e))

        return JsonResponse(
            {'status': 'error'},
            status=500
        )

# ==========================================
# MENGUNDUH GAMBAR QRIS
# ==========================================

@login_required(login_url='login')
def gambar_qris(request, gateway_id):

    gateway = get_object_or_404(
        TransaksiGateway,
        pk=gateway_id
    )

    if not gateway.qr_code_url:
        raise Http404("Gambar QRIS tidak tersedia.")

    try:
        # Pastikan URL berasal dari Midtrans.
        alamat = urlparse(gateway.qr_code_url)

        if (
            alamat.scheme != 'https'
            or not alamat.hostname
            or not (
                alamat.hostname == 'midtrans.com'
                or alamat.hostname.endswith('.midtrans.com')
            )
        ):
            raise ValueError('URL QRIS tidak valid.')

        # Ambil gambar dari server Midtrans.
        with urlopen(gateway.qr_code_url, timeout=20) as hasil:
            gambar = hasil.read()
            tipe_gambar = hasil.headers.get_content_type()

        if not tipe_gambar.startswith('image/'):
            raise ValueError('File yang diterima bukan gambar QRIS.')

        # Kirim gambar sebagai file unduhan.
        response = HttpResponse(
            gambar,
            content_type=tipe_gambar
        )

        ekstensi = {
            'image/png': 'png',
            'image/jpeg': 'jpg',
            'image/webp': 'webp',
        }.get(tipe_gambar, 'png')

        response['Content-Disposition'] = (
            f'attachment; filename="QRIS-{gateway.order_id}.{ekstensi}"'
        )

        return response

    except Exception as e:
        print('ERROR UNDUH QRIS:', repr(e))
        messages.error(
            request,
            'Gagal mengunduh gambar QRIS. Silakan coba lagi.'
        )
        return redirect('pembayaran')


# ==========================================
# PENGELUARAN OPERASIONAL
# TAMBAH, EDIT, HAPUS, FILTER, DAN RIWAYAT
# ==========================================

@login_required(login_url='login')
def pengeluaran(request):

    kategori_pilihan = Pengeluaran.KATEGORI_PENGELUARAN

    # ==========================================
    # PROSES HAPUS PENGELUARAN
    # ==========================================

    if request.method == 'POST' and request.POST.get('aksi') == 'hapus':

        pengeluaran_id = request.POST.get('pengeluaran_id')

        data = get_object_or_404(
            Pengeluaran,
            pk=pengeluaran_id
        )

        data.delete()

        messages.success(
            request,
            'Data pengeluaran berhasil dihapus.'
        )

        return redirect('pengeluaran')

    # ==========================================
    # PROSES TAMBAH DAN EDIT PENGELUARAN
    # ==========================================

    if request.method == 'POST':

        pengeluaran_id = request.POST.get('pengeluaran_id')

        tanggal = parse_date(
            request.POST.get('tanggal_pengeluaran', '')
        )

        kategori = request.POST.get('kategori', '')
        nama_pengeluaran = request.POST.get('nama_pengeluaran', '').strip()
        keterangan = request.POST.get('keterangan', '').strip()
        jumlah_input = request.POST.get('jumlah', '')

        try:

            # VALIDASI TANGGAL
            if not tanggal:
                raise ValueError('Tanggal pengeluaran wajib diisi.')
            # VALIDASI Nama Pengeluaran
            if not nama_pengeluaran:
               raise ValueError('Nama pengeluaran wajib diisi.')
            # VALIDASI KATEGORI
            if kategori not in dict(kategori_pilihan):
                raise ValueError('Kategori pengeluaran tidak valid.')

            # VALIDASI KETERANGAN
            if not keterangan:
                raise ValueError('Keterangan pengeluaran wajib diisi.')

            # VALIDASI NOMINAL
            jumlah = Decimal(jumlah_input)

            if not jumlah.is_finite() or jumlah <= 0:
                raise ValueError(
                    'Nominal pengeluaran harus lebih dari nol.'
                )

            # ----------------------------------
            # EDIT DATA PENGELUARAN
            # ----------------------------------

            if pengeluaran_id:

                data = get_object_or_404(
                    Pengeluaran,
                    pk=pengeluaran_id
                )

                data.tanggal_pengeluaran = tanggal
                data.kategori = kategori
                data.nama_pengeluaran = nama_pengeluaran
                data.keterangan = keterangan
                data.jumlah = jumlah

                data.save()

                messages.success(
                    request,
                    'Data pengeluaran berhasil diperbarui.'
                )

            # ----------------------------------
            # TAMBAH DATA PENGELUARAN
            # ----------------------------------

            else:

                Pengeluaran.objects.create(
                    tanggal_pengeluaran=tanggal,
                    kategori=kategori,
                    nama_pengeluaran=nama_pengeluaran,
                    keterangan=keterangan,
                    jumlah=jumlah
                )

                messages.success(
                    request,
                    'Pengeluaran berhasil ditambahkan.'
                )

        except (ValueError, TypeError, InvalidOperation) as e:

            messages.error(
                request,
                f'Gagal menyimpan pengeluaran: {str(e)}'
            )

        except Exception as e:

            print('ERROR PENGELUARAN:', repr(e))

            messages.error(
                request,
                'Terjadi kesalahan saat menyimpan pengeluaran.'
            )

        return redirect('pengeluaran')

    # ==========================================
    # MENAMPILKAN RIWAYAT PENGELUARAN
    # ==========================================

    daftar_pengeluaran = Pengeluaran.objects.all()
        # ==========================================
    # FILTER TANGGAL DAN KATEGORI
    # ==========================================

    tanggal_awal = request.GET.get('tanggal_awal', '')
    tanggal_akhir = request.GET.get('tanggal_akhir', '')
    filter_kategori = request.GET.get('filter_kategori', '')

    # Inisialisasi variabel tanggal
    tanggal_awal_parsed = None
    tanggal_akhir_parsed = None

    # FILTER TANGGAL AWAL
    if tanggal_awal:
        tanggal_awal_parsed = parse_date(tanggal_awal)

        if tanggal_awal_parsed is not None:
            daftar_pengeluaran = daftar_pengeluaran.filter(
                tanggal_pengeluaran__gte=tanggal_awal_parsed
            )
        else:
            messages.warning(
                request,
                'Format tanggal awal tidak valid.'
            )

    # FILTER TANGGAL AKHIR
    if tanggal_akhir:
        tanggal_akhir_parsed = parse_date(tanggal_akhir)

        if tanggal_akhir_parsed is not None:
            daftar_pengeluaran = daftar_pengeluaran.filter(
                tanggal_pengeluaran__lte=tanggal_akhir_parsed
            )
        else:
            messages.warning(
                request,
                'Format tanggal akhir tidak valid.'
            )

    # FILTER KATEGORI
    if filter_kategori:
        if filter_kategori in dict(kategori_pilihan):
            daftar_pengeluaran = daftar_pengeluaran.filter(
                kategori=filter_kategori
            )
        else:
            messages.warning(
                request,
                'Kategori filter tidak valid.'
            )
    # ==========================================
    # TOTAL PENGELUARAN BULAN BERJALAN
    # ==========================================

    hari_ini = timezone.localdate()

    total_pengeluaran_bulanan = Pengeluaran.objects.filter(
        tanggal_pengeluaran__year=hari_ini.year,
        tanggal_pengeluaran__month=hari_ini.month
    ).aggregate(
        total=Sum('jumlah')
    )['total'] or Decimal('0')

    # ==========================================
    # JUMLAH SELURUH DATA PENGELUARAN
    # ==========================================

    jumlah_pengeluaran = Pengeluaran.objects.count()

    # ==========================================
    # DATA UNTUK HTML
    # ==========================================

    context = {
        'daftar_pengeluaran': daftar_pengeluaran,
        'kategori_pilihan': kategori_pilihan,

        'total_bulanan': total_pengeluaran_bulanan,
        'jumlah_pengeluaran': jumlah_pengeluaran,

        'tanggal_awal': tanggal_awal,
        'tanggal_akhir': tanggal_akhir,
        'filter_kategori': filter_kategori,
    }

    return render(
        request,
        'laundry/pengeluaran.html',
        context
    )


# ==========================================
# STATUS CUCIAN
# CARI, TAMPILKAN, PERBARUI, DAN RIWAYAT
# ==========================================

@login_required(login_url='login')
def status_cucian(request):

    # ======================================
    # PROSES PERUBAHAN STATUS CUCIAN
    # ======================================

    if request.method == 'POST':

        transaksi_id = request.POST.get('transaksi_id', '').strip()
        status_baru = request.POST.get('status_cucian', '').strip()

        try:
            # VALIDASI ID TRANSAKSI
            if not transaksi_id:
                raise ValueError('Transaksi belum dipilih.')

            if not transaksi_id.isdigit():
                raise ValueError('ID transaksi tidak valid.')

            # VALIDASI PILIHAN STATUS
            if status_baru not in dict(Transaksi.PILIHAN_STATUS):
                raise ValueError('Pilihan status tidak valid.')

            # PROSES UPDATE DAN PENYIMPANAN RIWAYAT
            with db_transaction.atomic():

                # AMBIL TRANSAKSI DAN KUNCI BARIS DATABASE
                data_transaksi = (
                    Transaksi.objects
                    .select_for_update()
                    .filter(pk=transaksi_id)
                    .first()
                )

                # CEK APAKAH TRANSAKSI DITEMUKAN
                if data_transaksi is None:
                    raise ValueError('Transaksi tidak ditemukan.')

                # SIMPAN STATUS LAMA
                status_lama = data_transaksi.status_cucian

                # CEK APAKAH STATUS BERUBAH
                if status_lama == status_baru:
                    raise ValueError(
                        'Status cucian tidak mengalami perubahan.'
                    )

                # PERBARUI STATUS TRANSAKSI
                data_transaksi.status_cucian = status_baru
                data_transaksi.save(
                    update_fields=['status_cucian']
                )

                # SIMPAN RIWAYAT PERUBAHAN STATUS
                riwayat_baru =RiwayatStatusCucian.objects.create(
                    transaksi=data_transaksi,
                    status=status_baru,
                    keterangan=(
                        f'Status berubah dari {status_lama} '
                         f'menjadi {status_baru}'
                    )
                )

                # AMBIL PENGATURAN NOTIFIKASI
                pengaturan = PengaturanLaundry.objects.filter(pk=1).first()

                # CEK PENGATURAN BERDASARKAN STATUS
                boleh_notifikasi = False

                if pengaturan:
                    if status_baru == 'Selesai':
                        boleh_notifikasi = pengaturan.notif_selesai
                    else:
                        boleh_notifikasi = pengaturan.notif_status

                # BUAT NOTIFIKASI JIKA DIIZINKAN
                if boleh_notifikasi:
                    buat_notifikasi(
                        jenis='Status Cucian',
                        informasi=(
                            f'Status cucian transaksi ID '
                            f'{data_transaksi.pk} berubah dari '
                            f'{status_lama} menjadi {status_baru}.'
                        ),
                        transaksi=data_transaksi,
                        kode_event=f'Status Cucian-{riwayat_baru.pk}'
                    )

            # PESAN JIKA BERHASIL
            messages.success(
                request,
                'Status cucian berhasil diperbarui.'
            )

        except ValueError as e:
            messages.error(request, str(e))

        except Exception as e:
            print('ERROR STATUS CUCIAN:', repr(e))
            messages.error(
                request,
                'Terjadi kesalahan saat memperbarui status cucian.'
            )

        # KEMBALI KE HALAMAN DENGAN TRANSAKSI YANG DIPILIH
        if transaksi_id.isdigit():
            return redirect(
                f'{request.path}?cari={transaksi_id}'
            )

        return redirect('status_cucian')

    # ======================================
    # PENCARIAN TRANSAKSI
    # ======================================

    cari_transaksi = request.GET.get('cari', '').strip()

    # AMBIL SELURUH DATA TRANSAKSI
    daftar_transaksi = (
        Transaksi.objects
        .select_related('pelanggan')
        .all()
        .order_by('-tanggal_dibuat')
    )

    # MENYIAPKAN TRANSAKSI YANG DIPILIH
    transaksi_dipilih = None

    if cari_transaksi:

        if cari_transaksi.isdigit():

            transaksi_dipilih = (
                daftar_transaksi
                .filter(pk=cari_transaksi)
                .first()
            )

        else:
            daftar_transaksi = daftar_transaksi.none()

    # ======================================
    # RIWAYAT STATUS CUCIAN
    # ======================================
    riwayat_status = RiwayatStatusCucian.objects.none()

    if transaksi_dipilih:
        riwayat_status = (
        RiwayatStatusCucian.objects
        .filter(transaksi=transaksi_dipilih)
        .order_by('-tanggal_perubahan')
    )


    # ======================================
    # DATA YANG DIKIRIM KE HTML
    # ======================================

    context = {
        'daftar_transaksi': daftar_transaksi,
        'transaksi_dipilih': transaksi_dipilih,
        'riwayat_status': riwayat_status,
        'pilihan_status': Transaksi.PILIHAN_STATUS,
        'cari_transaksi': cari_transaksi,
        'jumlah_transaksi': Transaksi.objects.count(),
    }

    # ======================================
    # TAMPILKAN HALAMAN STATUS CUCIAN
    # ======================================

    return render(
        request,
        'laundry/status_cucian.html',
        context
    )
# ==========================================
# FUNGSI PEMBANTU MEMBUAT NOTIFIKASI
# ==========================================

def buat_notifikasi(
    jenis,
    informasi,
    transaksi=None,
    status_pengiriman='Belum Dikirim',
    kode_event=None
):
    pelanggan = transaksi.pelanggan if transaksi else None

    if not kode_event:
        kode_event = (
            f"{jenis}-"
            f"{transaksi.pk if transaksi else 'INTERNAL'}-"
            f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
        )

    data_notifikasi, created = Notifikasi.objects.get_or_create(
        kode_event=kode_event,
        defaults={
            'transaksi': transaksi,
            'jenis': jenis,
            'nama_pelanggan': (
                pelanggan.nama_pelanggan if pelanggan else ''
            ),
            'nomor_telepon': (
                pelanggan.no_telepon if pelanggan else ''
            ),
            'informasi': informasi,
            'status_pengiriman': status_pengiriman
        }
    )

    return data_notifikasi


# ==========================================
# PEMERIKSAAN NOTIFIKASI JATUH TEMPO ESTIMASI
# ==========================================

def periksa_notifikasi_jatuh_tempo():

    hari_ini = timezone.localdate()

    # Periksa transaksi yang tanggal estimasinya sudah tiba
    # atau terlewati, tetapi belum selesai atau diambil.
    transaksi_terlambat = Transaksi.objects.filter(
        tanggal_estimasi__lte=hari_ini
    ).exclude(
        status_cucian__in=['Selesai', 'Sudah Diambil']
    ).select_related('pelanggan')

    for item in transaksi_terlambat:
        buat_notifikasi(
            jenis='Jatuh Tempo Estimasi',
            informasi=(
                f'Transaksi ID {item.pk} atas nama '
                f'{item.pelanggan.nama_pelanggan} telah mencapai '
                f'tanggal estimasi {item.tanggal_estimasi:%d-%m-%Y}, '
                f'tetapi cucian belum selesai.'
            ),
            transaksi=item,
            kode_event=f'Jatuh Tempo Estimasi-{item.pk}'
        )

# ==========================================
# NOTIFIKASI
# MENAMPILKAN, MEMFILTER, DAN MEMPERBARUI
# STATUS PENGIRIMAN NOTIFIKASI
# ==========================================

@login_required(login_url='login')
def notifikasi(request):
    # PERIKSA NOTIFIKASI JATUH TEMPO
    periksa_notifikasi_jatuh_tempo()

    # LANJUTKAN KODE NOTIFIKASI YANG SUDAH ADA
    # ======================================
    # MEMPERBARUI STATUS PENGIRIMAN
    # ======================================

    if request.method == 'POST':

        notifikasi_id = request.POST.get('notifikasi_id')

        data_notifikasi = get_object_or_404(
            Notifikasi,
            pk=notifikasi_id
        )

        # NOTIFIKASI INTERNAL TIDAK DIKIRIM KE PELANGGAN
        if data_notifikasi.status_pengiriman == 'Internal':

            messages.warning(
                request,
                'Notifikasi internal tidak perlu dikirim ke WhatsApp.'
            )

        else:

            data_notifikasi.status_pengiriman = 'Terkirim'

            data_notifikasi.save(
                update_fields=['status_pengiriman']
            )

            messages.success(
                request,
                'Status notifikasi berhasil diperbarui menjadi Terkirim.'
            )

        return redirect('notifikasi')

    # ======================================
    # MENGAMBIL SELURUH DATA NOTIFIKASI
    # ======================================

    semua_notifikasi = Notifikasi.objects.select_related(
        'transaksi',
        'transaksi__pelanggan'
    ).order_by('-tanggal_dibuat')

    # ======================================
    # MENGHITUNG RINGKASAN NOTIFIKASI
    # ======================================

    total_notifikasi = semua_notifikasi.count()

    total_status = semua_notifikasi.filter(
        jenis='Status Cucian'
    ).count()

    total_pembayaran = semua_notifikasi.filter(
        jenis='Pembayaran'
    ).count()

    # ======================================
    # MENGAMBIL FILTER DARI HTML
    # ======================================

    cari = request.GET.get('cari', '').strip()

    filter_jenis = request.GET.get('jenis', '').strip()

    filter_pengiriman = request.GET.get(
        'pengiriman', ''
    ).strip()

    daftar_notifikasi = semua_notifikasi

    # ======================================
    # PENCARIAN NOTIFIKASI
    # BERDASARKAN ID TRANSAKSI DAN PELANGGAN
    # ======================================

    if cari:
        pencarian = (
            Q(nama_pelanggan__icontains=cari) |
            Q(nomor_telepon__icontains=cari) |
            Q(informasi__icontains=cari)
        )

        if cari.isdigit():
            pencarian |= Q(transaksi__pk=int(cari))

        daftar_notifikasi = daftar_notifikasi.filter(pencarian)

    # ======================================
    # FILTER JENIS NOTIFIKASI
    # ======================================

    if filter_jenis:

        if filter_jenis in dict(Notifikasi.PILIHAN_JENIS):

            daftar_notifikasi = daftar_notifikasi.filter(
                jenis=filter_jenis
            )

        else:
            filter_jenis = ''

    # ======================================
    # FILTER STATUS PENGIRIMAN
    # ======================================

    if filter_pengiriman:

        if filter_pengiriman in dict(
            Notifikasi.PILIHAN_PENGIRIMAN
        ):

            daftar_notifikasi = daftar_notifikasi.filter(
                status_pengiriman=filter_pengiriman
            )

        else:
            filter_pengiriman = ''

    # ======================================
    # DATA UNTUK HTML NOTIFIKASI
    # ======================================

    context = {
        'daftar_notifikasi': daftar_notifikasi,

        'total_notifikasi': total_notifikasi,

        'total_status': total_status,

        'total_pembayaran': total_pembayaran,

        'pilihan_jenis': Notifikasi.PILIHAN_JENIS,

        'pilihan_pengiriman': Notifikasi.PILIHAN_PENGIRIMAN,

        'cari': cari,

        'filter_jenis': filter_jenis,

        'filter_pengiriman': filter_pengiriman,
    }

    return render(
        request,
        'laundry/notifikasi.html',
        context
    )



# ==========================================
# LAPORAN
# ==========================================

@login_required(login_url='login')
def laporan(request):

    # 1. MENENTUKAN PERIODE LAPORAN
    hari_ini = timezone.localdate()
    awal_bulan = hari_ini.replace(day=1)

    tanggal_mulai_input = request.GET.get('tanggal_mulai', '')
    tanggal_selesai_input = request.GET.get('tanggal_selesai', '')
    filter_status = request.GET.get('status_pembayaran', '')

    mulai = (
        parse_date(tanggal_mulai_input)
        if tanggal_mulai_input else awal_bulan
    )

    selesai = (
        parse_date(tanggal_selesai_input)
        if tanggal_selesai_input else hari_ini
    )

    if not mulai or not selesai or mulai > selesai:
        messages.warning(request, 'Periode tanggal tidak valid.')
        mulai = awal_bulan
        selesai = hari_ini

    tanggal_mulai = mulai.isoformat()
    tanggal_selesai = selesai.isoformat()

    # 2. MENGAMBIL DATA TRANSAKSI
    semua_transaksi = list(
        Transaksi.objects
        .select_related('pelanggan')
        .filter(
            tanggal_masuk__range=(mulai, selesai)
        )
        .order_by('-tanggal_masuk', '-pk')
    )

    # FILTER STATUS PEMBAYARAN
    pilihan_status_pembayaran = [
        'Belum Bayar',
        'Belum Lunas',
        'Lunas',
    ]

    daftar_transaksi = semua_transaksi

    if filter_status in pilihan_status_pembayaran:
        daftar_transaksi = [
            transaksi
            for transaksi in semua_transaksi
            if transaksi.status_pembayaran == filter_status
        ]
    else:
        filter_status = ''

    # 3. MENGAMBIL DATA PEMBAYARAN
    daftar_pembayaran = list(
        Pembayaran.objects
        .select_related(
            'transaksi',
            'transaksi__pelanggan'
        )
        .filter(
            tanggal_pembayaran__range=(mulai, selesai)
        )
        .order_by('-tanggal_pembayaran', '-id')
    )

    # 4. MENGAMBIL DATA PENGELUARAN
    daftar_pengeluaran = list(
        Pengeluaran.objects
        .filter(
            tanggal_pengeluaran__range=(mulai, selesai)
        )
        .order_by('-tanggal_pengeluaran', '-id')
    )

    # 5. MENGHITUNG RINGKASAN TRANSAKSI
    total_transaksi = len(semua_transaksi)

    total_tagihan = sum(
        (
            transaksi.total_biaya or Decimal('0')
            for transaksi in semua_transaksi
        ),
        Decimal('0')
    )

    total_dp = sum(
        (
            transaksi.dp or Decimal('0')
            for transaksi in semua_transaksi
        ),
        Decimal('0')
    )

    total_sisa_pembayaran = sum(
        (
            transaksi.sisa_pembayaran
            for transaksi in semua_transaksi
        ),
        Decimal('0')
    )

    # 6. MENGHITUNG RINCIAN PEMBAYARAN
    total_pembayaran = len(daftar_pembayaran)

    total_tunai = sum(
        (
            pembayaran.jumlah_tunai or Decimal('0')
            for pembayaran in daftar_pembayaran
        ),
        Decimal('0')
    )

    total_qris = sum(
        (
            pembayaran.jumlah_qris or Decimal('0')
            for pembayaran in daftar_pembayaran
        ),
        Decimal('0')
    )

    total_pembayaran_lanjutan = sum(
        (
            pembayaran.jumlah_pembayaran or Decimal('0')
            for pembayaran in daftar_pembayaran
        ),
        Decimal('0')
    )

    # 7. MENGHITUNG PENDAPATAN DAN PENGELUARAN
    total_pendapatan = (
        total_dp + total_pembayaran_lanjutan
    )

    total_pengeluaran = sum(
        (
            pengeluaran.jumlah or Decimal('0')
            for pengeluaran in daftar_pengeluaran
        ),
        Decimal('0')
    )

    # LABA BERSIH
    laba_bersih = total_pendapatan - total_pengeluaran

    # 8. MENYIAPKAN DATA OMZET BULANAN DAN GRAFIK
    nama_bulan = [
        'Januari', 'Februari', 'Maret',
        'April', 'Mei', 'Juni',
        'Juli', 'Agustus', 'September',
        'Oktober', 'November', 'Desember'
    ]

    omzet_bulanan = []
    grafik_label = []
    grafik_pendapatan = []
    grafik_pengeluaran = []

    bulan_sekarang = mulai.replace(day=1)
    bulan_akhir = selesai.replace(day=1)

    while bulan_sekarang <= bulan_akhir:

        # Batas tanggal dalam bulan yang dipilih
        hari_terakhir = calendar.monthrange(
            bulan_sekarang.year,
            bulan_sekarang.month
        )[1]

        batas_awal = max(mulai, bulan_sekarang)

        batas_akhir = min(
            selesai,
            bulan_sekarang.replace(day=hari_terakhir)
        )

        # DP berdasarkan tanggal transaksi
        dp_bulanan = (
            Transaksi.objects
            .filter(
                tanggal_masuk__range=(
                    batas_awal,
                    batas_akhir
                )
            )
            .aggregate(total=Sum('dp'))['total']
            or Decimal('0')
        )

        # Pembayaran lanjutan berdasarkan tanggal pembayaran
        pembayaran_bulanan = (
            Pembayaran.objects
            .filter(
                tanggal_pembayaran__range=(
                    batas_awal,
                    batas_akhir
                )
            )
            .aggregate(total=Sum('jumlah_pembayaran'))['total']
            or Decimal('0')
        )

        pendapatan_bulanan = (
            dp_bulanan + pembayaran_bulanan
        )

        # Pengeluaran berdasarkan tanggal pengeluaran
        pengeluaran_bulanan = (
            Pengeluaran.objects
            .filter(
                tanggal_pengeluaran__range=(
                    batas_awal,
                    batas_akhir
                )
            )
            .aggregate(total=Sum('jumlah'))['total']
            or Decimal('0')
        )

        label_bulan = (
            f"{nama_bulan[bulan_sekarang.month - 1]} "
            f"{bulan_sekarang.year}"
        )

        omzet_bulanan.append({
            'bulan': label_bulan,
            'pendapatan': pendapatan_bulanan,
            'pengeluaran': pengeluaran_bulanan,
            'laba_bersih': (
                pendapatan_bulanan - pengeluaran_bulanan
            ),
        })

        grafik_label.append(label_bulan)
        grafik_pendapatan.append(float(pendapatan_bulanan))
        grafik_pengeluaran.append(float(pengeluaran_bulanan))

        # Pindah ke bulan berikutnya
        if bulan_sekarang.month == 12:
            bulan_sekarang = date(
                bulan_sekarang.year + 1, 1, 1
            )
        else:
            bulan_sekarang = date(
                bulan_sekarang.year,
                bulan_sekarang.month + 1,
                1
            )

    # 9. DATA YANG DIKIRIM KE HTML
    context = {
        'tanggal_mulai': tanggal_mulai,
        'tanggal_selesai': tanggal_selesai,

        'filter_status': filter_status,
        'pilihan_status_pembayaran': pilihan_status_pembayaran,

        'daftar_transaksi': daftar_transaksi,
        'daftar_pembayaran': daftar_pembayaran,
        'daftar_pengeluaran': daftar_pengeluaran,

        'total_transaksi': total_transaksi,
        'total_tagihan': total_tagihan,
        'total_dp': total_dp,
        'total_sisa_pembayaran': total_sisa_pembayaran,

        'total_pembayaran': total_pembayaran,
        'total_tunai': total_tunai,
        'total_qris': total_qris,
        'total_pembayaran_lanjutan': total_pembayaran_lanjutan,

        'total_pendapatan': total_pendapatan,
        'total_pengeluaran': total_pengeluaran,
        'laba_bersih': laba_bersih,

        'omzet_bulanan': omzet_bulanan,

        'grafik_label': json.dumps(grafik_label),
        'grafik_pendapatan': json.dumps(grafik_pendapatan),
        'grafik_pengeluaran': json.dumps(grafik_pengeluaran),
    }

    return render(
        request,
        'laundry/laporan.html',
        context
    )


# ==========================================
# DASHBOARD
# ==========================================

@login_required(login_url='login')
def dashboard(request):

    # ==========================================
    # RINGKASAN DATA
    # ==========================================

    total_pelanggan = Pelanggan.objects.count()

    total_transaksi = Transaksi.objects.count()

    semua_transaksi = list(
        Transaksi.objects
        .select_related('pelanggan')
        .prefetch_related('pembayaran')
        .order_by('-tanggal_dibuat', '-pk')
    )

    # ==========================================
    # TOTAL PENDAPATAN DITERIMA
    # TERMASUK DP DAN PEMBAYARAN LANJUTAN
    # ==========================================

    total_dp = (
        Transaksi.objects.aggregate(
            total=Sum('dp')
        )['total'] or Decimal('0')
    )

    total_pembayaran_lanjutan = (
        Pembayaran.objects.aggregate(
            total=Sum('jumlah_pembayaran')
        )['total'] or Decimal('0')
    )

    pendapatan_diterima = (
        total_dp + total_pembayaran_lanjutan
    )

    # ==========================================
    # CUCIAN BELUM DIAMBIL
    # ==========================================

    cucian_belum_diambil = Transaksi.objects.filter(
        status_cucian='Selesai'
    ).count()

    # ==========================================
    # TRANSAKSI BELUM LUNAS
    # ==========================================

    transaksi_belum_lunas = [
        item for item in semua_transaksi
        if item.sisa_pembayaran > 0
    ]

    jumlah_belum_lunas = len(transaksi_belum_lunas)

    # ==========================================
    # GRAFIK PENDAPATAN 7 HARI TERAKHIR
    # ==========================================

    hari_ini = timezone.localdate()

    grafik_label = []
    grafik_pendapatan = []

    for i in range(6, -1, -1):

        tanggal = hari_ini - timezone.timedelta(days=i)

        # DP berdasarkan tanggal masuk transaksi
        dp_harian = (
            Transaksi.objects.filter(
                tanggal_masuk=tanggal
            ).aggregate(
                total=Sum('dp')
            )['total'] or Decimal('0')
        )

        # Pembayaran lanjutan berdasarkan tanggal pembayaran
        pembayaran_harian = (
            Pembayaran.objects.filter(
                tanggal_pembayaran=tanggal
            ).aggregate(
                total=Sum('jumlah_pembayaran')
            )['total'] or Decimal('0')
        )

        pendapatan_harian = (
            dp_harian + pembayaran_harian
        )

        grafik_label.append(
            tanggal.strftime('%d-%m')
        )

        grafik_pendapatan.append(
            float(pendapatan_harian)
        )

    # ==========================================
    # GRAFIK STATUS CUCIAN
    # ==========================================

    pilihan_status = Transaksi.PILIHAN_STATUS

    grafik_status_label = []
    grafik_status_data = []

    for kode, nama in pilihan_status:

        jumlah = Transaksi.objects.filter(
            status_cucian=kode
        ).count()

        grafik_status_label.append(nama)
        grafik_status_data.append(jumlah)

    # ==========================================
    # NOTIFIKASI TERBARU
    # ==========================================

    notifikasi_terbaru = (
        Notifikasi.objects
        .select_related(
            'transaksi',
            'transaksi__pelanggan'
        )
        .order_by('-tanggal_dibuat')[:5]
    )

    # ==========================================
    # TRANSAKSI TERBARU
    # ==========================================

    transaksi_terbaru = (
        Transaksi.objects
        .select_related('pelanggan')
        .order_by('-tanggal_dibuat', '-pk')[:5]
    )

    # ==========================================
    # DATA UNTUK DASHBOARD.HTML
    # ==========================================

    context = {
        'total_pelanggan': total_pelanggan,
        'total_transaksi': total_transaksi,

        'pendapatan_diterima': pendapatan_diterima,

        'cucian_belum_diambil': cucian_belum_diambil,
        'jumlah_belum_lunas': jumlah_belum_lunas,

        'grafik_label': json.dumps(grafik_label),
        'grafik_pendapatan': json.dumps(grafik_pendapatan),

        'grafik_status_label': json.dumps(grafik_status_label),
        'grafik_status_data': json.dumps(grafik_status_data),

        'notifikasi_terbaru': notifikasi_terbaru,
        'transaksi_terbaru': transaksi_terbaru,
    }

    return render(
        request,
        'laundry/dashboard.html',
        context
    )


# ==========================================
# PENGATURAN LAUNDRY
# ==========================================

@login_required
def pengaturan(request):

    # Mengambil pengaturan yang tersimpan.
    # Jika belum ada, buat data pengaturan pertama.
    data_pengaturan, created = PengaturanLaundry.objects.get_or_create(
        pk=1
    )

    if request.method == 'POST':

        # PROFIL USAHA
        data_pengaturan.nama_usaha = request.POST.get(
            'nama_usaha', ''
        ).strip()

        data_pengaturan.nomor_usaha = request.POST.get(
            'nomor_usaha', ''
        ).strip()

        data_pengaturan.alamat_usaha = request.POST.get(
            'alamat_usaha', ''
        ).strip()

        # ESTIMASI LAYANAN
        data_pengaturan.estimasi_cuci_setrika = request.POST.get(
            'estimasi_cuci_setrika', '4 Hari'
        ).strip()

        data_pengaturan.estimasi_cuci_lipat = request.POST.get(
            'estimasi_cuci_lipat', '4 Hari'
        ).strip()

        data_pengaturan.estimasi_express = request.POST.get(
            'estimasi_express', '1 Hari'
        ).strip()

        # PENGATURAN NOTIFIKASI
        data_pengaturan.notif_status = (
            'notif_status' in request.POST
        )

        data_pengaturan.notif_dp = (
            'notif_dp' in request.POST
        )

        data_pengaturan.notif_lunas = (
            'notif_lunas' in request.POST
        )

        data_pengaturan.notif_selesai = (
            'notif_selesai' in request.POST
        )

        # SIMPAN KE DATABASE
        data_pengaturan.save()

        messages.success(
            request,
            'Pengaturan berhasil disimpan.'
        )

        return redirect('pengaturan')

    return render(
        request,
        'laundry/pengaturan.html',
        {
            'pengaturan': data_pengaturan
        }
    )
