# HARKAT LANSIA — Docker MVP
Prototipe aplikasi web responsif untuk ekosistem perawatan lansia berbasis komunitas.

## Fitur
- Dashboard jumlah lansia, layanan aktif, dan lansia prioritas.
- Registrasi dan pendataan lansia.
- Pencatatan permintaan layanan serta pembaruan status.
- Pendataan kader, relawan, caregiver, dan pendamping.
- Database SQLite persisten melalui Docker volume.

## Menjalankan
Butuh Docker Engine/Desktop dan Docker Compose:
```bash
docker compose up --build -d
```
Buka http://localhost:8080

Hentikan:
```bash
docker compose down
```
Data tetap tersimpan di volume `harkat_data`. Hapus volume hanya jika memang ingin menghapus data:
```bash
docker compose down -v
```

## Catatan penting
Ini MVP demonstrasi/pilot, belum siap untuk produksi atau penyimpanan data kesehatan sensitif. Sebelum dipakai sungguhan, tambahkan autentikasi dan otorisasi berbasis peran, enkripsi, audit log, backup, persetujuan pemrosesan data, kebijakan retensi, SOP perlindungan lansia, dan uji keamanan. Gunakan data dummy saat demo. Aplikasi bukan alat diagnosis dan tidak menggantikan tenaga kesehatan.
