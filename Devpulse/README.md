## Status fitur

- Autentikasi JWT, monitor, pengecekan terjadwal, incident, analitik, dan halaman status publik: **selesai**.
- Preferensi notifikasi (alert level, kanal email, quiet hours, zona waktu): **selesai**. Dispatcher membaca preferensi saat pengiriman.
- Push notification, chat integration, dan on-call pager: **belum ada pengiriman**. Pengaturannya disimpan, tapi tidak mengirim apa pun.
- Digest harian untuk alert non-kritikal: **belum diimplementasikan**.

## Docker

`Dockerfile`, `docker-compose.yml`, dan `.dockerignore` **belum diuji**. Jalankan `docker compose up --build` setelah Docker Desktop terpasang, lalu perbarui bagian ini.

## Perilaku notifikasi

- `all`: kirim setiap event incident.
- `incidents`: kirim incident dibuka dan dipulihkan.
- `critical`: kirim hanya incident yang sudah berjalan minimal 5 menit. Pemulihan dikirim hanya jika notifikasi "down"-nya juga terkirim.
- Quiet hours memakai aturan `critical` dalam rentang waktu yang ditentukan, sesuai zona waktu user.
- Notifikasi yang dilewati dihapus dari tabel, jadi tidak tersimpan sebagai riwayat.


-Digest harian: dikirim pukul 18:01 WIB untuk user dengan alert level critical, berisi incident singkat dalam 24 jam terakhir.
