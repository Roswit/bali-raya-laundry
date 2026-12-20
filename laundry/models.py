from django.db import models
from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from decimal import Decimal
from django.utils import timezone

# ==========================================
# MODEL PELANGGAN
# ==========================================

class Pelanggan(models.Model):

    JENIS_PELANGGAN = [
        ('Datang Langsung', 'Datang Langsung'),
        ('Antar-Jemput', 'Antar-Jemput'),
    ]

    id_pelanggan = models.CharField(
        max_length=10,
        unique=True,
        blank=True
    )

    nama_pelanggan = models.CharField(max_length=100)
    no_telepon = models.CharField(max_length=20)
    alamat = models.TextField()

    jenis_pelanggan = models.CharField(
        max_length=20,
        choices=JENIS_PELANGGAN
    )

    tanggal_terdaftar = models.DateTimeField()

    def save(self, *args, **kwargs):
        if not self.id_pelanggan:
            super().save(*args, **kwargs)

            self.id_pelanggan = f'PL{self.pk:03d}'

            super().save(update_fields=['id_pelanggan'])
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.nama_pelanggan

    class Meta:
        db_table = 'pelanggan'
        ordering = ['-tanggal_terdaftar']


# ==========================================
# MODEL TRANSAKSI
# ==========================================

class Transaksi(models.Model):

    PILIHAN_LAYANAN = [
        ('Cuci Setrika', 'Cuci Setrika'),
        ('Cuci Lipat', 'Cuci Lipat'),
        ('Cuci Saja', 'Cuci Saja'),
        ('Setrika Saja', 'Setrika Saja'),
        ('Cuci Selimut Saja', 'Cuci Selimut Saja'),
        ('Cuci Sprei Saja', 'Cuci Sprei Saja'),
        ('Cuci Bedcover Saja', 'Cuci Bedcover Saja'),
        ('Cuci Komplit', 'Cuci Komplit'),
    ]

    PILIHAN_KETERANGAN = [
        ('Reguler (4 Hari Cuci)', 'Reguler (4 Hari Cuci)'),
        ('Satuan', 'Satuan'),
        ('Express (1 Hari Cuci)', 'Express (1 Hari Cuci)'),
    ]

    PILIHAN_SATUAN = [
        ('Kg', 'Kilogram (Kg)'),
        ('Pcs', 'Satuan (Pcs)'),
    ]

    PILIHAN_STATUS = [
        ('Diterima', 'Diterima'),
        ('Diproses', 'Diproses'),
        ('Selesai', 'Selesai'),
        ('Sudah Diambil', 'Sudah Diambil'),
    ]

    # RELASI PELANGGAN
    pelanggan = models.ForeignKey(
        Pelanggan,
        on_delete=models.PROTECT,
        related_name='transaksi'
    )

    # INFORMASI TRANSAKSI
    tanggal_masuk = models.DateField()
    tanggal_estimasi = models.DateField()

    # DETAIL LAYANAN
    jenis_layanan = models.CharField(
        max_length=150,
        choices=PILIHAN_LAYANAN
    )

    keterangan = models.CharField(
        max_length=50,
        choices=PILIHAN_KETERANGAN
    )

    satuan = models.CharField(
        max_length=10,
        choices=PILIHAN_SATUAN
    )

    berat = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal('0.01'))
        ]
    )

    harga_per_kg = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal('0'))
        ]
    )

    # RINCIAN BIAYA
    total_biaya = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0')
    )

    # PEMBAYARAN AWAL / DP
    dp = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0'),
        validators=[
            MinValueValidator(Decimal('0'))
        ]
    )

    # STATUS CUCIAN
    status_cucian = models.CharField(
        max_length=30,
        choices=PILIHAN_STATUS,
        default='Diterima'
    )

    tanggal_dibuat = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        db_table = 'transaksi'
        ordering = ['-tanggal_dibuat']

    def clean(self):
        super().clean()

        if self.dp is not None and self.total_biaya is not None:
            if self.dp > self.total_biaya:
                raise ValidationError({
                    'dp': 'DP tidak boleh melebihi total biaya.'
                })

    def save(self, *args, **kwargs):

        # PERHITUNGAN TOTAL BIAYA
        self.total_biaya = (
            self.berat * self.harga_per_kg
        )

        super().save(*args, **kwargs)

    # TOTAL PEMBAYARAN LANJUTAN
    @property
    def total_pembayaran_lanjutan(self):

        total = self.pembayaran.aggregate(
            jumlah=models.Sum('jumlah_pembayaran')
        )['jumlah']

        return total or Decimal('0')

    # TOTAL UANG YANG SUDAH DIBAYARKAN
    @property
    def total_sudah_dibayar(self):

        return self.dp + self.total_pembayaran_lanjutan

    # SISA PEMBAYARAN
    @property
    def sisa_pembayaran(self):

        sisa = (
            self.total_biaya
            - self.total_sudah_dibayar
        )

        return max(sisa, Decimal('0'))

    # STATUS PEMBAYARAN
    @property
    def status_pembayaran(self):

        if self.sisa_pembayaran <= 0:
            return 'Lunas'

        elif self.total_sudah_dibayar > 0:
            return 'Belum Lunas'

        return 'Belum Bayar'

    def __str__(self):
        return f'Transaksi {self.pk}'


# ==========================================
# MODEL PEMBAYARAN
# ==========================================

class Pembayaran(models.Model):

    PILIHAN_METODE = [
        ('Tunai', 'Tunai'),
        ('QRIS', 'QRIS'),
        ('Tunai + QRIS', 'Tunai + QRIS'),
    ]

    # RELASI TRANSAKSI
    transaksi = models.ForeignKey(
        Transaksi,
        on_delete=models.PROTECT,
        related_name='pembayaran'
    )

    # TANGGAL PEMBAYARAN
    # Dibuat nullable sementara untuk penyesuaian
    # migrasi dari struktur pembayaran sebelumnya.
    tanggal_pembayaran = models.DateField(
        null=True,
        blank=True
    )

    # PEMBAYARAN TUNAI
    jumlah_tunai = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0'),
        validators=[
            MinValueValidator(Decimal('0'))
        ]
    )

    # PEMBAYARAN QRIS
    jumlah_qris = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0'),
        validators=[
            MinValueValidator(Decimal('0'))
        ]
    )

    # TOTAL PEMBAYARAN
    jumlah_pembayaran = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0')
    )

    # METODE PEMBAYARAN
    metode_pembayaran = models.CharField(
        max_length=30,
        choices=PILIHAN_METODE,
        blank=True
    )

    # KETERANGAN
    keterangan = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    # WAKTU PENCATATAN
    tanggal_dibuat = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        db_table = 'pembayaran'
        ordering = ['-tanggal_pembayaran', '-id']

    def clean(self):
        super().clean()

        if self.jumlah_tunai < 0 or self.jumlah_qris < 0:
            raise ValidationError(
                'Nominal pembayaran tidak boleh negatif.'
            )

        if self.jumlah_tunai == 0 and self.jumlah_qris == 0:
            raise ValidationError(
                'Masukkan nominal pembayaran tunai atau QRIS.'
            )

        if self.transaksi_id:

            pembayaran_lain = self.transaksi.pembayaran.exclude(
                pk=self.pk
            ).aggregate(
                total=models.Sum('jumlah_pembayaran')
            )['total'] or Decimal('0')

            sisa = (
                self.transaksi.total_biaya
                - self.transaksi.dp
                - pembayaran_lain
            )

            jumlah_baru = self.jumlah_tunai + self.jumlah_qris

            if jumlah_baru > sisa:
                raise ValidationError(
                    'Pembayaran melebihi sisa tagihan transaksi.'
                )

    def save(self, *args, **kwargs):

        # HITUNG TOTAL PEMBAYARAN
        self.jumlah_pembayaran = (
            self.jumlah_tunai + self.jumlah_qris
        )

        # TENTUKAN METODE PEMBAYARAN
        if self.jumlah_tunai > 0 and self.jumlah_qris > 0:

            self.metode_pembayaran = 'Tunai + QRIS'

        elif self.jumlah_tunai > 0:

            self.metode_pembayaran = 'Tunai'

        elif self.jumlah_qris > 0:

            self.metode_pembayaran = 'QRIS'

        super().save(*args, **kwargs)

    def __str__(self):
        return f'Pembayaran Transaksi {self.transaksi_id}'


# ==========================================
# MODEL TRANSAKSI QRIS MIDTRANS
# ==========================================

class TransaksiGateway(models.Model):

    PILIHAN_STATUS = [
        ('pending', 'Menunggu Pembayaran'),
        ('settlement', 'Berhasil'),
        ('capture', 'Berhasil'),
        ('expire', 'Kedaluwarsa'),
        ('cancel', 'Dibatalkan'),
        ('deny', 'Ditolak'),
        ('failure', 'Gagal'),
    ]

    transaksi = models.ForeignKey(
        Transaksi,
        on_delete=models.PROTECT,
        related_name='transaksi_gateway'
    )

    order_id = models.CharField(
        max_length=100,
        unique=True
    )

    transaction_id = models.CharField(
        max_length=100,
        blank=True
    )

    jumlah = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    status = models.CharField(
        max_length=20,
        choices=PILIHAN_STATUS,
        default='pending'
    )

    qr_code_url = models.URLField(
        max_length=1000,
        blank=True
    )

    tanggal_dibuat = models.DateTimeField(
        auto_now_add=True
    )

    tanggal_diperbarui = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        db_table = 'transaksi_gateway'
        ordering = ['-tanggal_dibuat']
        verbose_name = 'Transaksi Gateway'
        verbose_name_plural = 'Transaksi Gateway'

    def __str__(self):
        return f'{self.order_id} - {self.status}'


# ==========================================
# MODEL PENGELUARAN OPERASIONAL
# ==========================================

class Pengeluaran(models.Model):

    KATEGORI_PENGELUARAN = [
        ('Gaji karyawan', 'Gaji karyawan'),
        ('Pembelian deterjen', 'Pembelian deterjen'),
        ('Pembelian pewangi', 'Pembelian pewangi'),
        ('Biaya listrik', 'Biaya listrik'),
        ('Biaya gas', 'Biaya gas'),
        ('Biaya air', 'Biaya air'),
        ('Perlengkapan laundry', 'Perlengkapan laundry'),
        ('Lain-lain', 'Lain-lain'),
    ]

    # TANGGAL PENGELUARAN
    tanggal_pengeluaran = models.DateField(
        default=timezone.localdate
    )

    # KATEGORI PENGELUARAN
    kategori = models.CharField(
        max_length=100,
        choices=KATEGORI_PENGELUARAN
    )

    # NAMA PENGELUARAN
    nama_pengeluaran = models.CharField(
        max_length=150
    )

    # KETERANGAN TAMBAHAN
    keterangan = models.CharField(
        max_length=255,
        blank=True
    )

    # NOMINAL PENGELUARAN
    jumlah = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal('0.01'))
        ]
    )

    # WAKTU DATA DIBUAT
    tanggal_dibuat = models.DateTimeField(
        auto_now_add=True
    )

    # WAKTU DATA DIPERBARUI
    tanggal_diperbarui = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        db_table = 'pengeluaran'
        ordering = ['-tanggal_pengeluaran', '-id']
        verbose_name = 'Pengeluaran'
        verbose_name_plural = 'Data Pengeluaran'

    def __str__(self):
        return f'{self.nama_pengeluaran} - Rp{self.jumlah}'
    
# ==========================================
# MODEL RIWAYAT STATUS CUCIAN
# ==========================================

class RiwayatStatusCucian(models.Model):

    PILIHAN_STATUS =[
        ('Diterima', 'Diterima'),
        ('Diproses', 'Diproses'),
        ('Selesai', 'Selesai'),
        ('Sudah Diambil', 'Sudah Diambil'),
    ]

    transaksi = models.ForeignKey(
        Transaksi,
        on_delete=models.CASCADE,
        related_name='riwayat_status'
    )

    status = models.CharField(
        max_length=30,
        choices=PILIHAN_STATUS
    )

    tanggal_perubahan = models.DateTimeField(
        auto_now_add=True
    )

    keterangan = models.CharField(
        max_length=255,
        blank=True
    )

    class Meta:
        db_table = 'riwayat_status_cucian'
        ordering = ['-tanggal_perubahan']
        verbose_name = 'Riwayat Status Cucian'
        verbose_name_plural = 'Riwayat Status Cucian'

    def __str__(self):
        return f'{self.transaksi} - {self.status}'


# ==========================================
# MODEL NOTIFIKASI
# ==========================================

class Notifikasi(models.Model):

    PILIHAN_JENIS = [
        ('Status Cucian', 'Status Cucian'),
        ('Pembayaran', 'Pembayaran'),
        ('Pengingat Pengambilan', 'Pengingat Pengambilan'),
        ('Jatuh Tempo Estimasi', 'Jatuh Tempo Estimasi'),
    ]

    PILIHAN_PENGIRIMAN = [
        ('Belum Dikirim', 'Belum Dikirim'),
        ('Terkirim', 'Terkirim'),
        ('Internal', 'Internal'),
    ]

    # RELASI TRANSAKSI
    transaksi = models.ForeignKey(
        Transaksi,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifikasi'
    )

    # IDENTITAS EVENT NOTIFIKASI
    kode_event = models.CharField(
        max_length=100,
        unique=True
    )

    # JENIS NOTIFIKASI
    jenis = models.CharField(
        max_length=40,
        choices=PILIHAN_JENIS
    )

    # DATA PELANGGAN
    nama_pelanggan = models.CharField(
        max_length=100,
        blank=True
    )

    nomor_telepon = models.CharField(
        max_length=20,
        blank=True
    )

    # INFORMASI NOTIFIKASI
    informasi = models.TextField()

    # STATUS PENGIRIMAN
    status_pengiriman = models.CharField(
        max_length=20,
        choices=PILIHAN_PENGIRIMAN,
        default='Belum Dikirim'
    )

    # WAKTU NOTIFIKASI DIBUAT
    tanggal_dibuat = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        db_table = 'notifikasi'
        ordering = ['-tanggal_dibuat']
        verbose_name = 'Notifikasi'
        verbose_name_plural = 'Data Notifikasi'

    def __str__(self):
        return f'{self.jenis} - {self.transaksi_id or "-"}'


# ==========================================
# MODEL PENGATURAN LAUNDRY
# ==========================================

class PengaturanLaundry(models.Model):

    # PROFIL USAHA
    nama_usaha = models.CharField(
        max_length=150,
        default='Bali Raya Laundry'
    )

    nomor_usaha = models.CharField(
        max_length=20,
        blank=True
    )

    alamat_usaha = models.TextField(
        blank=True
    )

    # ESTIMASI LAYANAN
    estimasi_cuci_setrika = models.CharField(
        max_length=50,
        default='4 Hari'
    )

    estimasi_cuci_lipat = models.CharField(
        max_length=50,
        default='4 Hari'
    )

    estimasi_express = models.CharField(
        max_length=50,
        default='1 Hari'
    )

    # PENGATURAN NOTIFIKASI
    notif_status = models.BooleanField(default=True)
    notif_dp = models.BooleanField(default=True)
    notif_lunas = models.BooleanField(default=True)
    notif_selesai = models.BooleanField(default=True)

    # WAKTU PEMBARUAN
    tanggal_diperbarui = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        db_table = 'pengaturan_laundry'
        verbose_name = 'Pengaturan Laundry'
        verbose_name_plural = 'Pengaturan Laundry'

    def __str__(self):
        return self.nama_usaha
