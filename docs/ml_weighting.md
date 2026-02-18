# ML Weighting untuk Akun Kecil

Parameter
- SMALL_TRADE_N_SECONDS: ambang waktu (detik) untuk mendeteksi small-trade. Default 60.
- SMALL_TRADE_WEIGHT_MODE: mode pembobotan, `ignore` atau `halve`. Default `ignore`.

Deteksi Small-Trade
- Kriteria: balance < $120, volume <= 0.01, time_in_trade_sec < N.
- Sumber data: trade_history.market_state (time_in_trade_sec), trade_history.volume, trade_history.balance.

Logika Pembobotan
- ignore: trade tidak berkontribusi ke successful_trades (success=0). total_trades tetap bertambah agar audit tetap utuh.
- halve: kontribusi sukses dikurangi 50% secara deterministik (berbasis parity trade_id).

Integrasi
- Pembobotan diterapkan pada update_last_trade_result saat outcome final direkam.
- Transparansi: setiap penyesuaian direkam via system_logs (kategori ML_WEIGHT).

Dampak pada Metrik
- Success rate pada ml_insights menjadi lebih representatif untuk akun besar karena small-trade berkontribusi rendah atau nol.
- Avg_profit tetap dicatat agar akuntabilitas keuangan tidak hilang.

Menjalankan Tes
- `python -m unittest discover -s tests -p "test_*.py"`
- Test memvalidasi mode `ignore` dan `halve` untuk edge case micro-entry dan durasi < N.
