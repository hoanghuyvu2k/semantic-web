@echo off
REM === Chạy chế độ clb và xuất ra merged.ttl ===
python csv_to_ttl_clb.py --csv clb.csv --ontology football_ontology_enriched_fixed.ttl --out merged_output.ttl --base http://example.org/football#
REM === Dùng chính merged.ttl làm ontology để nối thêm stadium vào ===
python csv_to_ttl_stadium.py --csv stadium.csv --ontology merged_output.ttl --out merged_output.ttl --base http://example.org/football#
REM === Merge player ===
python csv_to_ttl_player.py --csv player.csv --ontology merged_output.ttl --out merged_output.ttl --base http://example.org/football#
REM === Merge coach ===
python csv_to_ttl_coach.py --csv coach.csv --ontology merged_output.ttl --out merged_output.ttl --base http://example.org/football#
REM === Merge all ===
python csv_to_ttl_tournament.py --csv tournament.csv --ontology merged_output.ttl --out merged_output.ttl --base http://example.org/football#
REM === Merge match ===
python csv_to_ttl_referee.py --csv referee.csv --ontology merged_output.ttl --out merged_output.ttl --base http://example.org/football#
REM === Merge match ===
python csv_to_ttl_match.py --csv match.csv --ontology merged_output.ttl --out merged_output.ttl --base http://example.org/football#
echo Đã hoàn tất. Kết quả trong file merged.ttl
pause