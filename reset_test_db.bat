@echo off
mysql -u root -p1234 -e "DROP DATABASE IF EXISTS maintenance_db_test; CREATE DATABASE maintenance_db_test;"
echo ✅ Base de pruebas reiniciada (vacía)
pause