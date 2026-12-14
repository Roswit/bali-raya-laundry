
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('laundry', '0003_alter_pelanggan_tanggal_terdaftar_pembayaran'),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE TABLE `pembayaran` (
                    `id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY,
                    `tanggal_pembayaran` date NULL,
                    `jumlah_tunai` numeric(12, 2) NOT NULL,
                    `jumlah_qris` numeric(12, 2) NOT NULL,
                    `jumlah_pembayaran` numeric(12, 2) NOT NULL,
                    `metode_pembayaran` varchar(30) NOT NULL,
                    `keterangan` varchar(255) NULL,
                    `tanggal_dibuat` datetime(6) NOT NULL,
                    `transaksi_id` bigint NOT NULL,
                    CONSTRAINT `pembayaran_transaksi_id_db0a4589_fk_transaksi_id`
                    FOREIGN KEY (`transaksi_id`)
                    REFERENCES `transaksi` (`id`)
                );
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
