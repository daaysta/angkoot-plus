# Kesepakatan integrasi (salin ke README kedua kelompok)

Isi satu tabel per kelompok yang dipakai. Kosongkan nilai asli (API key) di dokumen yang dipublikasikan.

## Kelompok 1: [NAMA KELOMPOK KONDISI JALAN]

| Butir | Isi |
|---|---|
| Base URL | https://[NAMA].stei.fun/api |
| Endpoint yang dipakai | GET /reports?city= (laporan banjir/macet) |
| Format data | JSON: id, type, lat, lon, severity, created_at (sesuaikan) |
| Autentikasi | header X-API-Key (satu key per kelompok) |
| Batas pemanggilan | [contoh: 10 permintaan per detik] |
| Dipakai untuk | menambah waktu tunggu/tempuh bila ada hambatan dekat jalur trayek |
| Akun uji | [ya/tidak] |
| Kontak | [nama, WhatsApp/GitHub] |
| Tanggal disepakati | [..] |

## Kelompok 2: [NAMA KELOMPOK PARIWISATA]

| Butir | Isi |
|---|---|
| Base URL | https://[NAMA].stei.site/api |
| Endpoint yang dipakai | GET /destinations?lat=&lon=&radius_km= |
| Format data | JSON: id, nama, lat, lng, cerita (sesuaikan) |
| Autentikasi | [X-API-Key atau Bearer JWT] |
| Batas pemanggilan | [..] |
| Dipakai untuk | daftar tujuan dan lokasinya untuk rencana angkot |
| Akun uji | [..] |
| Kontak | [..] |
| Tanggal disepakati | [..] |

## Yang Angkoot sediakan untuk mereka

| Butir | Isi |
|---|---|
| Base URL | https://[NAMA-KELOMPOK].stei.fun/api |
| Endpoint | GET /routes, /stops, /eta?stop_id=&route_id=&extra_delay_min= |
| Autentikasi | X-API-Key (dibuat administrator lewat POST /api/admin/api-keys) |
| Dokumentasi | /api/docs dan openapi.yaml di repo Angkoot |
