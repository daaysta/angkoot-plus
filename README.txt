ANGKOOT PLUS - LAYANAN INTEGRASI (TUGAS 3, II3160 TST)
======================================================

Ringkasan
---------
Angkoot Plus adalah layanan baru yang menggabungkan layanan inti Angkoot (milik kelompok ini)
dengan layanan >= 2 kelompok lain dan 2 API publik, lalu menjawab satu pertanyaan:
"Naik angkot apa dari titik A ke destinasi B, berapa lama, dan apa hambatannya?"

Layanan ini BUKAN bagian STB. Jalankan di laptop atau server lain.

Arsitektur
----------
  Browser / aplikasi
        |
  Angkoot Plus (FastAPI, port 8000)  <-- layanan integrasi (repo ini)
        |-- Angkoot core (STB)            : trayek, titik pantau, ETA            [X-API-Key]
        |-- Kelompok kondisi jalan        : laporan banjir/macet (GET /reports)   [X-API-Key]
        |-- Kelompok pariwisata           : destinasi (GET /destinations)         [sesuai kesepakatan]
        |-- Open-Meteo (publik)           : curah hujan di titik asal
        |-- OSRM (publik)                 : jarak jalan titik turun -> tujuan

Alur /api/trip
--------------
1. Ambil titik asal dan semua trayek dari Angkoot.
2. Ambil destinasi dari kelompok pariwisata (atau pakai koordinat cadangan dest_lat/dest_lon).
3. Ambil laporan banjir/macet dari kelompok kondisi jalan, dan cuaca dari Open-Meteo.
4. Untuk tiap trayek yang melewati titik asal dan berakhir dekat tujuan:
   - hambatan = laporan dalam radius 400 m dari titik-titik antara naik dan turun
   - tambahan waktu = min(15, 4 x jumlah hambatan) + penalti hujan (>=0,3 mm: 1; >=2: 3; >=5: 5 menit)
   - ETA dari Angkoot dengan parameter extra_delay_min = tambahan waktu tersebut
   - jarak jalan titik turun -> tujuan dari OSRM (cadangan: jarak lurus x 1,3), kecepatan jalan 4,5 km/jam
5. Pilih trayek dengan total waktu terpendek (tunggu + di angkot + jalan kaki); sisanya jadi alternatif.

Anti-Corruption Layer (app/acl.py)
----------------------------------
Istilah kelompok lain diterjemahkan ke model Angkoot: "titik banjir/macet" menjadi "hambatan",
dan beragam nama field (lat/latitude, lon/lng/longitude, type/jenis, name/nama/title) dinormalkan.
Respons berupa daftar langsung atau dibungkus {data|items|results: [...]} sama-sama dikenali.

Tahan gangguan (syarat Tugas 3)
-------------------------------
- Timeout per panggilan (TIMEOUT_S, bawaan 4 detik) dan satu kali coba ulang.
- Cache (CACHE_TTL_S, bawaan 120 detik) dan "stale-if-error": bila layanan lain mati, data terakhir
  tetap dipakai dan ditandai status "stale".
- Kondisi jalan, cuaca, dan OSRM mati: layanan tetap menjawab, dengan catatan jelas di bidang "notes".
- Destinasi mati: pakai koordinat cadangan; bila tidak ada, jawaban 503 berisi petunjuk yang jelas.
- Angkoot mati: jawaban 503 dengan pesan berbahasa Indonesia (aplikasi tidak crash).

Endpoint
--------
GET /api/health                       cek hidup
GET /api/stops                        titik pantau Angkoot
GET /api/destinations?near_stop_id=   destinasi (dinormalkan)
GET /api/trip?from_stop_id=&destination_id=[&dest_lat=&dest_lon=][&city=]
GET /api/upstreams/status             cek semua layanan yang dipakai
GET /api/audit/calls?limit=           log pemanggilan layanan lain (BUKTI integrasi)
GET /                                 tampilan web
GET /api/docs                         Swagger UI

Menjalankan
-----------
Mode mock (tanpa kelompok lain):
  cp .env.example .env
  docker compose --profile mock up -d --build
  buka http://localhost:8000

Tanpa Docker:
  pip install -r requirements.txt
  uvicorn mocks.server:app --port 9000        (terminal 1)
  USE_MOCKS=true uvicorn app.main:create_app --factory --port 8000   (terminal 2)

Mode asli (setelah kelompok lain siap): isi .env
  USE_MOCKS=false
  ANGKOOT_BASE_URL=https://NAMA.stei.fun/api      ANGKOOT_API_KEY=...
  FLOOD_BASE_URL=...  FLOOD_API_KEY=...            (dari API Registry)
  DEST_BASE_URL=...   DEST_API_KEY=...
lalu: docker compose up -d --build
Kontrak yang diasumsikan untuk mock mengikuti contoh slide (GET /reports dengan X-API-Key). Bila kontrak
asli berbeda, sesuaikan app/acl.py (normalisasi) dan jalur di app/planner.py.

Bukti integrasi
---------------
- Tiap panggilan ke layanan lain dicatat (layanan, jalur, status, waktu respons) di logs/calls.jsonl
  dan dapat dilihat lewat /api/audit/calls atau tombol "Lihat log pemanggilan" di halaman web.
- Screenshot untuk pengumpulan: /api/upstreams/status, /api/audit/calls, dan hasil /api/trip.

Kesepakatan dengan kelompok lain (isi sebelum dikumpulkan)
----------------------------------------------------------
Lihat docs/kesepakatan-integrasi.md. Salin tabelnya ke README kedua kelompok.

Pengujian
---------
  pip install -r requirements-dev.txt
  PYTHONPATH=. pytest -q tests
Mencakup: normalisasi format, penggabungan 4 sumber data, pengaruh hambatan dan hujan pada ETA,
kegagalan tiap layanan, cache stale, pengamanan opsional, dan log pemanggilan.
